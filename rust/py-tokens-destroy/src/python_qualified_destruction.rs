//! Typed qualification and anchor identity for the canonical destruction set owner.

use pyo3::exceptions::{PyKeyError, PyTypeError, PyValueError};
use pyo3::prelude::*;
use pyo3::types::{PyBool, PyDict, PyInt, PyList, PySet, PyString, PyTuple};

use np_python_bridge::python_scalar_bridge::{
    Value, attr, call, dict_copy, exact_fields, exact_int, fields, get, map, sequence, string,
    truth, tuple, values,
};

pub(super) const RULES: &str = "quorune.rules.qualified_destruction";
const AFFECTED: &str = "quorune.affected_permanents";
const QUERY: &str = "quorune.object_predicate";
const IMMUTABLE: &str = "quorune.replacement.immutable";
const FILTER: &str = "quorune.mana_value_filter";
const ACTIVATION: &str = "quorune.semantic_runtime.activated_abilities";
const COST: &str = "quorune.compiler.activated_costs";
const HISTORY: &str = "quorune.damage_turn_history";
const COMBAT: &str = "combat_damaged_controller_mana_value_destruction";
const RELATIVE: &str = "target_relative_power_destruction";
pub(super) const SAME_NAME: &str = "same_name_anchored_destruction";
pub(super) const SOURCE_EXCLUSION: &str = "source_incarnation_exclusion_version";

fn error(msg: &str) -> PyErr {
    PyValueError::new_err(msg.to_owned())
}
fn range_error(py: Python<'_>, message: &str) -> PyErr {
    match attr(py, AFFECTED, "AffectedPermanentSetError").and_then(|class| class.call1((message,)))
    {
        Ok(value) => PyErr::from_value(value),
        Err(err) => err,
    }
}

fn as_fields(value: &Value<'_>, other: &Value<'_>) -> PyResult<bool> {
    let frozen = attr(value.py(), IMMUTABLE, "FrozenMap")?;
    frozen.call1((value,))?.eq(frozen.call1((other,))?)
}

fn exact_text(value: &Value<'_>) -> PyResult<bool> {
    Ok(value.get_type().is(&value.py().get_type::<PyString>()) && value.len()? != 0)
}
fn head_is(variable: &Value<'_>, word: &str) -> PyResult<bool> {
    truth(&variable.call_method1("startswith", (word,))?)
}
fn kind_is(value: &Value<'_>, kind: &str) -> PyResult<bool> {
    Ok(map(value)? && get(value, "selection_kind")?.eq(kind)?)
}
fn none(py: Python<'_>) -> Value<'_> {
    py.None().into_bound(py)
}
fn is_int(value: &Value<'_>) -> bool {
    value.get_type().is(&value.py().get_type::<PyInt>())
}

fn setup_set<'py>(
    instance: &Value<'py>,
    params: &Bound<'py, PyDict>,
    controls: &[(&str, &Value<'py>)],
) -> PyResult<()> {
    let py = instance.py();
    attr(py, AFFECTED, "AffectedPermanentSetSpec")?
        .getattr("__init__")?
        .call((instance,), Some(params))?;
    let store = attr(py, "builtins", "object")?.getattr("__setattr__")?;
    for (field, value) in controls {
        store.call1((instance, *field, value))?;
    }
    Ok(())
}
fn board_query<'py>(py: Python<'py>, kind: &str) -> PyResult<Value<'py>> {
    let kwargs = fields!(py, "zones" => ("battlefield",));
    if kind == COMBAT {
        kwargs.set_item("excluded_types", ("land",))?;
    }
    if kind == RELATIVE {
        kwargs.set_item("types_all", ("creature",))?;
    }
    call(py, QUERY, "ObjectQuerySpec", (), Some(&kwargs))
}
fn init_combat<'py>(
    instance: &Value<'py>,
    value: &Value<'py>,
    controllers: &Value<'py>,
) -> PyResult<()> {
    let py = instance.py();
    if controllers.is_none() {
        if !value.eq(call(
            py,
            "quorune.query_effect_amount_model",
            "CastXAmountSpec",
            (),
            None,
        )?)? {
            return Err(range_error(
                py,
                "An unbound combat damage set requires its announced X",
            ));
        }
    } else {
        let mut valid =
            is_int(value) && controllers.is_instance_of::<PyTuple>() && truth(controllers)?;
        if valid {
            for seat in controllers.try_iter()? {
                let seat = seat?;
                if !exact_text(&seat)? || head_is(&seat, "$")? {
                    valid = false;
                    break;
                }
            }
        }
        if !valid
            || !controllers.eq(PyTuple::new(
                py,
                values(&call(
                    py,
                    "builtins",
                    "sorted",
                    (PySet::new(py, values(controllers)?)?,),
                    None,
                )?)?,
            )?)?
        {
            return Err(range_error(
                py,
                "A bound combat damage set requires a fixed X and unique player seats",
            ));
        }
    }
    let comparison = attr(py, FILTER, "ManaValueComparison")?.getattr("EQUAL")?;
    let filter = call(py, FILTER, "ManaValueFilter", (comparison, value), None)?;
    setup_set(
        instance,
        &fields!(py, "query" => board_query(py, COMBAT)?, "mana_value_filter" => filter),
        &[("controllers", controllers)],
    )
}
fn init_targets<'py>(
    instance: &Value<'py>,
    kind: &str,
    first: &Value<'py>,
    second: &Value<'py>,
    restriction: Option<&Value<'py>>,
) -> PyResult<()> {
    let py = instance.py();
    if kind == RELATIVE {
        if !first.is_instance(&attr(py, RULES, "RelativePowerDestructionScope")?)?
            || !exact_text(second)?
        {
            return Err(range_error(
                py,
                "Relative-power destruction requires one typed comparison and target",
            ));
        }
        return setup_set(
            instance,
            &fields!(py, "query" => board_query(py, RELATIVE)?),
            &[("scope", first), ("target_ref", second)],
        );
    }
    for id in [first, second] {
        if !exact_text(id)? || !id.eq(id.call_method0("strip")?)? {
            return Err(range_error(
                py,
                "Same-name destruction needs one target and one resolving stack object",
            ));
        }
    }
    let no_type = none(py);
    let restriction = restriction.unwrap_or(&no_type);
    let query = if restriction.is_none() {
        board_query(py, SAME_NAME)?
    } else {
        let scope = checked_name_type(restriction)?;
        call(
            py,
            QUERY,
            "ObjectQuerySpec",
            (),
            Some(&fields!(py, "zones" => ("battlefield",), "types_all" => (scope,))),
        )?
    };
    setup_set(
        instance,
        &fields!(py, "query" => query),
        &[
            ("target_ref", first),
            ("stack_ref", second),
            ("permanent_type", restriction),
        ],
    )
}

pub(super) fn named_type(value: &str) -> Option<&'static str> {
    ["artifact", "enchantment", "land"]
        .into_iter()
        .find(|kind| *kind == value)
}

fn checked_name_type(value: &Value<'_>) -> PyResult<&'static str> {
    if exact_text(value)? {
        if let Some(scope) = named_type(&value.extract::<String>()?) {
            return Ok(scope);
        }
    }
    Err(range_error(value.py(), "Unknown same-name permanent type"))
}

fn name_target_schema<'py>(restriction: &Value<'py>) -> PyResult<Value<'py>> {
    let py = restriction.py();
    if restriction.is_none() {
        return target_schema(py, SAME_NAME, false);
    }
    let scope = checked_name_type(restriction)?;
    call(
        py,
        "quorune.compiler.direct_target",
        "DirectPermanentTargetSpec",
        (),
        Some(&fields!(py, "types_any" => (scope,))),
    )?
    .call_method0("to_target_schema")
}

pub(super) fn typed_name_template<'py>(
    restriction: &Value<'py>,
    mechanics: &Value<'py>,
) -> PyResult<Value<'py>> {
    let py = restriction.py();
    let schema = name_target_schema(restriction)?;
    let spec = call(
        py,
        RULES,
        "SameNameAnchoredDestructionSetSpec",
        ("$target.0", "$stack", restriction),
        None,
    )?;
    let effect = destruction_effect(&spec, &string(py, "$source"))?;
    tuple(
        py,
        &[
            string(py, "same-name-anchored-destruction-v2"),
            tuple(py, &[effect])?,
            schema,
            mechanics.clone(),
        ],
    )
}

fn target_schema<'py>(py: Python<'py>, kind: &str, controlled: bool) -> PyResult<Value<'py>> {
    if kind == SAME_NAME {
        return call(
            py,
            "quorune.compiler.direct_target",
            "DirectPermanentTargetSpec",
            (),
            Some(&fields!(py, "types_none" => ("land",))),
        )?
        .call_method0("to_target_schema");
    }
    let dict = fields!(py, "zones" => PyList::new(py, ["battlefield"])?, "categories" => PyList::new(py, ["permanent"])?,
                        "count" => 1, "types_any" => PyList::new(py, ["creature"])?);
    if controlled {
        dict.set_item("controller_relation", "you")?;
    }
    Ok(dict.into_any())
}

fn construct_kind<'py>(py: Python<'py>, kind: &str) -> PyResult<Value<'py>> {
    if kind == COMBAT {
        let amount = call(
            py,
            "quorune.query_effect_amount_model",
            "CastXAmountSpec",
            (),
            None,
        )?;
        call(
            py,
            RULES,
            "CombatDamagedControllerDestructionSpec",
            (amount,),
            None,
        )
    } else {
        call(
            py,
            RULES,
            "SameNameAnchoredDestructionSetSpec",
            ("$target.0", "$stack"),
            None,
        )
    }
}

fn wire_set<'py>(instance: &Value<'py>, kind: &str) -> PyResult<Value<'py>> {
    let py = instance.py();
    let dict = fields!(py, "selection_kind" => kind, "schema_version" => 1);
    if kind == COMBAT {
        dict.set_item(
            "mana_value_filter",
            instance
                .getattr("mana_value_filter")?
                .call_method0("to_dict")?,
        )?;
        let controllers = instance.getattr("controllers")?;
        dict.set_item(
            "controllers",
            if controllers.is_none() {
                none(py)
            } else {
                PyList::new(py, values(&controllers)?)?.into_any()
            },
        )?;
    } else {
        if kind == RELATIVE {
            dict.set_item("scope", instance.getattr("scope")?.getattr("value")?)?;
        }
        dict.set_item("target_ref", instance.getattr("target_ref")?)?;
        if kind == SAME_NAME {
            dict.set_item("stack_ref", instance.getattr("stack_ref")?)?;
            let restriction = instance.getattr("permanent_type")?;
            if !restriction.is_none() {
                dict.set_item("schema_version", 2)?;
                dict.set_item("permanent_type", checked_name_type(&restriction)?)?;
            }
        }
    }
    Ok(dict.into_any())
}

fn read_set<'py>(class: &Value<'py>, value: &Value<'py>, kind: &str) -> PyResult<Value<'py>> {
    let py = class.py();
    if kind == SAME_NAME && kind_is(value, kind)? && exact_int(&get(value, "schema_version")?, 2)? {
        if !exact_fields(
            value,
            &[
                "selection_kind",
                "schema_version",
                "target_ref",
                "stack_ref",
                "permanent_type",
            ],
        )? {
            return Err(range_error(
                py,
                "Typed same-name destruction needs its exact selection",
            ));
        }
        let scope = checked_name_type(&get(value, "permanent_type")?)?;
        return class.call1((get(value, "target_ref")?, get(value, "stack_ref")?, scope));
    }
    let (fields, invalid): (&[&str], &str) = match kind {
        COMBAT => (
            &[
                "selection_kind",
                "schema_version",
                "mana_value_filter",
                "controllers",
            ],
            "Combat damage destruction requires its closed versioned set",
        ),
        RELATIVE => (
            &["selection_kind", "schema_version", "scope", "target_ref"],
            "Relative-power destruction has a closed versioned selection",
        ),
        _ => (
            &[
                "selection_kind",
                "schema_version",
                "target_ref",
                "stack_ref",
            ],
            "Same-name destruction requires its closed versioned selection",
        ),
    };
    if !kind_is(value, kind)?
        || !exact_fields(value, fields)?
        || !exact_int(&get(value, "schema_version")?, 1)?
    {
        return Err(range_error(py, invalid));
    }
    if kind == RELATIVE {
        return class.call1((
            call(
                py,
                RULES,
                "RelativePowerDestructionScope",
                (get(value, "scope")?,),
                None,
            )?,
            get(value, "target_ref")?,
        ));
    }
    if kind == SAME_NAME {
        return class.call1((get(value, "target_ref")?, get(value, "stack_ref")?));
    }
    let value_filter = attr(py, FILTER, "ManaValueFilter")?
        .call_method1("from_dict", (get(value, "mana_value_filter")?,))?;
    let controllers = get(value, "controllers")?;
    if !value_filter
        .getattr("comparison")?
        .is(attr(py, FILTER, "ManaValueComparison")?.getattr("EQUAL")?)
        || (!controllers.is_none() && !sequence(&controllers))
    {
        return Err(range_error(
            py,
            "Combat damage destruction requires exact mana value and player seats",
        ));
    }
    let controllers = if controllers.is_none() {
        controllers
    } else {
        PyTuple::new(py, values(&controllers)?)?.into_any()
    };
    class.call1((value_filter.getattr("value")?, controllers))
}

fn destruction_effect<'py>(set: &Value<'py>, source: &Value<'py>) -> PyResult<Value<'py>> {
    Ok(fields!(set.py(), "op" => "destroy_all", "source" => source, "set" => set.call_method0("to_dict")?).into_any())
}

fn exact_instruction<'py>(value: &Value<'py>, bound: bool, kind: &str) -> PyResult<Value<'py>> {
    let py = value.py();
    let stripped = dict_copy(value)?;
    if bound {
        for field in ["reason", "_replacement_selections"] {
            stripped.call_method1("pop", (field, py.None()))?;
        }
    }
    let main = stripped.as_any();
    let raw = get(main, "set")?;
    let noun = if kind == RELATIVE {
        "Relative-power destruction"
    } else {
        "Same-name destruction"
    };
    if !exact_fields(main, &["op", "source", "set"])?
        || !get(main, "op")?.eq("destroy_all")?
        || (kind == RELATIVE && !kind_is(&raw, kind)?)
    {
        return Err(error(&format!(
            "{noun} requires its exact simultaneous instruction"
        )));
    }
    let cls = attr(
        py,
        RULES,
        if kind == RELATIVE {
            "RelativePowerDestructionSetSpec"
        } else {
            "SameNameAnchoredDestructionSetSpec"
        },
    )?;
    let spec = read_set(&cls, &raw, kind)?;
    let target = spec.getattr("target_ref")?;
    if kind == RELATIVE {
        if (bound && head_is(&target, "$")?)
            || (!bound && (!target.eq("$target.0")? || !get(main, "source")?.eq("$source")?))
        {
            return Err(error(
                "Relative-power destruction requires the resolving creature target",
            ));
        }
    } else if bound {
        if head_is(&target, "$")? || head_is(&spec.getattr("stack_ref")?, "$")? {
            return Err(error(
                "Same-name destruction requires its resolved stack and target",
            ));
        }
    } else if !target.eq("$target.0")?
        || !spec.getattr("stack_ref")?.eq("$stack")?
        || !as_fields(value, &destruction_effect(&spec, &string(py, "$source"))?)?
    {
        return Err(error(
            "Same-name destruction requires its original announced target",
        ));
    }
    Ok(spec)
}

fn closure_error(py: Python<'_>, source: &PyErr) -> bool {
    source.is_instance_of::<PyTypeError>(py)
        || source.is_instance_of::<PyValueError>(py)
        || source.is_instance_of::<PyKeyError>(py)
}

fn combat_node<'py>(effects: &Value<'py>, target: &Value<'py>) -> PyResult<Value<'py>> {
    let py = effects.py();
    if !target.is_none()
        || effects.len()? != 1
        || !as_fields(
            &effects.get_item(0)?,
            &destruction_effect(&construct_kind(py, COMBAT)?, &string(py, "$source"))?,
        )?
    {
        return tuple(py, &[]);
    }
    let markup = effects.get_item(0)?.get_item("set")?;
    let parsed = match read_set(
        &attr(py, RULES, "CombatDamagedControllerDestructionSpec")?,
        &markup,
        COMBAT,
    ) {
        Ok(spec) => spec,
        Err(err) if closure_error(py, &err) => return tuple(py, &[]),
        Err(err) => return Err(err),
    };
    let mut caps = vec![
        attr(
            py,
            RULES,
            "COMBAT_DAMAGED_CONTROLLER_DESTRUCTION_CAPABILITY",
        )?,
        string(py, "permanent.destroy.fixed_set"),
        attr(
            py,
            "quorune.public_history_query_model",
            "PUBLIC_HISTORY_QUERY_CAPABILITY",
        )?,
    ];
    caps.extend(values(
        &parsed
            .getattr("mana_value_filter")?
            .getattr("capability_dependencies")?,
    )?);
    tuple(py, &caps)
}

fn same_node<'py>(
    effects: &Value<'py>,
    target: &Value<'py>,
    mechanics: &Value<'py>,
) -> PyResult<Value<'py>> {
    let py = target.py();
    if effects.len()? != 1
        || !map(target)?
        || !get(target, "count")?.get_type().is(&py.get_type::<PyInt>())
        || !mechanics.contains("cr-115-targets")?
    {
        return tuple(py, &[]);
    }
    match exact_instruction(&effects.get_item(0)?, false, SAME_NAME) {
        Ok(spec)
            if as_fields(
                target,
                &name_target_schema(&spec.getattr("permanent_type")?)?,
            )? =>
        {
            attr(py, RULES, "SAME_NAME_ANCHORED_DESTRUCTION_DEPENDENCIES")
        }
        Ok(_) => tuple(py, &[]),
        Err(err) if closure_error(py, &err) => tuple(py, &[]),
        Err(err) => Err(err),
    }
}

fn combat_price(cost: &Value<'_>) -> PyResult<bool> {
    let py = cost.py();
    let limit = attr(py, "quorune.activation_usage", "ActivationLimit")?
        .getattr("ONCE_PER_TURN")?
        .getattr("value")?;
    if !map(cost)? || !get(cost, "activation_limit")?.eq(limit)? {
        return Ok(false);
    }
    let frozen = call(py, IMMUTABLE, "FrozenMap", (cost,), None)?;
    let ordinary = call(py, IMMUTABLE, "thaw_value", (frozen,), None)?;
    ordinary.del_item("activation_limit")?;
    truth(&call(
        py,
        "quorune.activation_x",
        "exact_mana_only_x_activation_cost",
        (ordinary,),
        None,
    )?)
}

fn state_kind_of(program: &Value<'_>, event: &str, zone: &str) -> PyResult<bool> {
    Ok(program.getattr("event")?.eq(event)? && program.getattr("active_zone")?.eq(zone)?)
}

fn program_deps<'py>(program: &Value<'py>, kind: &str) -> PyResult<Value<'py>> {
    let py = program.py();
    let effects = program.getattr("effects")?;
    let handlers = program.getattr("handlers")?;
    let raw = call(
        py,
        "quorune.rules.effect_shape_walkers",
        "nested_effects",
        ((&effects, &handlers),),
        None,
    )?;
    let marked = raw
        .try_iter()?
        .filter_map(|row| match row {
            Ok(effect) => match get(&effect, "set").and_then(|value| kind_is(&value, kind)) {
                Ok(true) => Some(Ok(effect)),
                Ok(false) => None,
                Err(err) => Some(Err(err)),
            },
            Err(err) => Some(Err(err)),
        })
        .collect::<PyResult<Vec<_>>>()?;
    let cap = attr(
        py,
        RULES,
        if kind == COMBAT {
            "COMBAT_DAMAGED_CONTROLLER_DESTRUCTION_CAPABILITY"
        } else {
            "SAME_NAME_ANCHORED_DESTRUCTION_CAPABILITY"
        },
    )?;
    if marked.is_empty() && !program.getattr("capability_dependencies")?.contains(cap)? {
        return tuple(py, &[]);
    }
    let target = program.getattr("target_schema")?;
    let required = if kind == COMBAT {
        combat_node(&effects, &target)?
    } else {
        same_node(&effects, &target, &program.getattr("coverage")?)?
    };
    let same_effects = equal_tuple(&tuple(py, &marked)?, &effects)?;
    let cost = program.getattr("cost_schema")?;
    let no_condition = program.getattr("event_condition")?.is_none();
    if kind == SAME_NAME {
        let ability = program.getattr("ability_id")?;
        if !truth(&required)?
            || !same_effects
            || !state_kind_of(program, "resolve", "stack")?
            || !exact_text(&ability)?
            || !head_is(&ability, "spell:")?
            || !cost.is_none()
            || !no_condition
            || truth(&handlers)?
        {
            return Err(error(
                "Same-name destruction requires its original single resolving spell",
            ));
        }
        return Ok(required);
    }
    if !truth(&required)?
        || !same_effects
        || !no_condition
        || !state_kind_of(program, "activate", "battlefield")?
        || !combat_price(&cost)?
        || handlers.len()? != 1
    {
        return Err(error(
            "Combat damage destruction requires its complete unlimited-timing once-per-turn X activation",
        ));
    }
    let abilities = call(
        py,
        ACTIVATION,
        "activated_abilities_from_descriptors",
        (handlers,),
        None,
    )?;
    if abilities.len()? != 1 {
        return Err(error(
            "Combat damage destruction needs the original activation descriptor",
        ));
    }
    let ability = abilities.get_item(0)?;
    if !ability
        .getattr("builtin_semantic_key")?
        .eq(program.getattr("key")?)?
        || !ability.getattr("zones")?.eq(("battlefield",))?
        || truth(&ability.getattr("mana_ability")?)?
        || truth(&ability.getattr("sorcery_speed")?)?
        || truth(&ability.getattr("activation_conditions")?)?
        || !ability.getattr("activation_limit")?.is(attr(
            py,
            "quorune.activation_usage",
            "ActivationLimit",
        )?
        .getattr("ONCE_PER_TURN")?)
        || !ability.getattr("target_schema")?.is_none()
        || !as_fields(
            &call(py, COST, "activated_ability_cost", (ability,), None)?,
            &cost,
        )?
    {
        return Err(error(
            "Combat damage destruction changed the original activated price or timing",
        ));
    }
    let mut more = values(&required)?;
    more.extend([
        attr(
            py,
            "quorune.activation_x",
            "ANNOUNCED_ACTIVATION_X_CAPABILITY",
        )?,
        attr(
            py,
            "quorune.activation_usage",
            "ACTIVATION_ONCE_PER_TURN_CAPABILITY",
        )?,
    ]);
    tuple(py, &more)
}

fn equal_tuple(first: &Value<'_>, second: &Value<'_>) -> PyResult<bool> {
    first.eq(PyTuple::new(first.py(), values(second)?)?)
}

fn trusted<'py>(host: &Value<'py>, item: &Value<'py>) -> PyResult<Value<'py>> {
    let py = host.py();
    let id = item.getattr("semantic_key")?;
    if !truth(&id)? {
        return Ok(none(py));
    }
    let program = host.getattr("semantics")?.call_method1("get", (id,))?;
    if program.is_none()
        || !truth(&host.call_method1("semantic_program_is_current_trusted", (&program,))?)?
    {
        Ok(none(py))
    } else {
        Ok(program)
    }
}

fn bind_combat<'py>(
    host: &Value<'py>,
    item: &Value<'py>,
    effect: &Value<'py>,
) -> PyResult<Value<'py>> {
    let py = host.py();
    let program = trusted(host, item)?;
    let context = item.getattr("context")?;
    let logical = get(&context, "source_logical_object_id")?;
    let exact = exact_text(&logical)?;
    let parts = if exact {
        logical.call_method1("rpartition", ("@",))?
    } else {
        none(py)
    };
    let active_seats = host.getattr("active_seats")?;
    let x = item.getattr("x_value")?;
    if !item.getattr("kind")?.eq("activated_ability")?
        || !get(&context, "currently_resolving")?.is(&PyBool::new(py, true))
        || truth(&item.getattr("targets")?)?
        || !active_seats.contains(item.getattr("controller")?)?
        || !exact
        || !parts.get_item(0)?.eq(item.getattr("source_object_id")?)?
        || !truth(&parts.get_item(2)?.call_method0("isdigit")?)?
        || !is_int(&x)
        || x.lt(0)?
        || program.is_none()
        || !truth(&program_deps(&program, COMBAT)?)?
    {
        return Err(error(
            "Combat damage destruction lost the original resolving source or announced X",
        ));
    }
    let initial = as_fields(
        effect,
        &destruction_effect(&construct_kind(py, COMBAT)?, &string(py, "$source"))?,
    )?;
    let players = call(
        py,
        HISTORY,
        "players_dealt_combat_damage_by_this_turn",
        (host.getattr("state")?, logical),
        None,
    )?;
    let mut controllers = Vec::new();
    for seat in players.try_iter()? {
        let seat = seat?;
        if active_seats.contains(&seat)? {
            controllers.push(seat);
        }
    }
    if controllers.is_empty() {
        if !initial {
            return Err(error(
                "Combat damage destruction lost its committed player set before resume",
            ));
        }
        return Ok(none(py));
    }
    let set = call(
        py,
        RULES,
        "CombatDamagedControllerDestructionSpec",
        (x, tuple(py, &controllers)?),
        None,
    )?;
    let result = destruction_effect(
        &set,
        &host.call_method1("_semantic_value", ("$source", item))?,
    )?;
    if initial {
        return Ok(result);
    }
    let prior = dict_copy(effect)?;
    let selected = prior.call_method1("pop", ("_replacement_selections", py.None()))?;
    if !sequence(&selected) || !truth(&selected)? || !as_fields(prior.as_any(), &result)? {
        return Err(error(
            "Combat damage destruction changed its bound set before replacement resume",
        ));
    }
    Ok(dict_copy(effect)?.into_any())
}

fn matching_names<'py>(
    host: &Value<'py>,
    anchor: &Value<'py>,
    rows: &Value<'py>,
) -> PyResult<Value<'py>> {
    let py = host.py();
    let names = PySet::new(
        py,
        values(&host.call_method1("public_zone_move_rules_names", (anchor,))?)?,
    )?;
    if names.is_empty() {
        return tuple(py, &[anchor.clone()]);
    }
    let mut selected = Vec::new();
    for row in rows.try_iter()? {
        let row = row?;
        if row.is(anchor)
            || !names
                .call_method1(
                    "isdisjoint",
                    (host.call_method1("public_zone_move_rules_names", (&row,))?,),
                )?
                .is_truthy()?
        {
            selected.push(row);
        }
    }
    tuple(py, &selected)
}

fn select_same<'py>(
    host: &Value<'py>,
    rows: &Value<'py>,
    spec: &Value<'py>,
    actor: &Value<'py>,
) -> PyResult<Value<'py>> {
    let py = host.py();
    let stack = host.getattr("state")?.getattr("stack")?;
    let desired = spec.getattr("stack_ref")?;
    let wanted = spec.getattr("target_ref")?;
    let mut original = none(py);
    for item in stack.try_iter()? {
        let item = item?;
        if item.getattr("ref")?.eq(&desired)? {
            original = item;
            break;
        }
    }
    if original.is_none() {
        return Err(range_error(
            py,
            "Same-name destruction lost its original revalidated resolving target",
        ));
    }
    let context = original.getattr("context")?;
    let kind = original.getattr("kind")?;
    if (!kind.eq("spell")? && !kind.eq("spell_copy")?)
        || !original.getattr("controller")?.eq(actor)?
        || !get(&context, "currently_resolving")?.is(&PyBool::new(py, true))
        || !get(&context, "targets_revalidated")?.is(&PyBool::new(py, true))
        || !equal_tuple(
            &tuple(py, &[wanted.clone()])?,
            &original.getattr("targets")?,
        )?
    {
        return Err(range_error(
            py,
            "Same-name destruction lost its original revalidated resolving target",
        ));
    }
    let program = trusted(host, &original)?;
    let restriction = spec.getattr("permanent_type")?;
    if program.is_none()
        || !truth(&program_deps(&program, SAME_NAME)?)?
        || !as_fields(
            &program.getattr("target_schema")?,
            &name_target_schema(&restriction)?,
        )?
    {
        return Err(range_error(
            py,
            "Same-name destruction needs its current trusted resolving spell",
        ));
    }
    let snapshots = get(&context, "target_snapshots")?;
    let snapshot = if map(&snapshots)? {
        snapshots.call_method1("get", (&wanted,))?
    } else {
        none(py)
    };
    let mut anchor = none(py);
    for row in rows.try_iter()? {
        let row = row?;
        if row.getattr("ref")?.eq(&wanted)? {
            anchor = row;
            break;
        }
    }
    if anchor.is_none()
        || (restriction.is_none() && anchor.getattr("types")?.contains("land")?)
        || (!restriction.is_none() && !anchor.getattr("types")?.contains(&restriction)?)
        || !map(&snapshot)?
        || !get(&snapshot, "object_id")?.eq(anchor.getattr("object_id")?)?
        || !is_int(&get(&snapshot, "zone_change_counter")?)
        || !truth(&call(
            py,
            "quorune.selection.target_query",
            "target_identity_matches_snapshot",
            (host, &wanted, snapshot),
            None,
        )?)?
    {
        return Err(range_error(
            py,
            "Same-name destruction requires its original current legal permanent",
        ));
    }
    if !restriction.is_none() {
        // select_affected_permanents already narrowed the rows to the printed type.
        return matching_names(host, &anchor, rows);
    }
    // Use the established rules-name membership function. Its value below
    // contributes only selection scope and cannot schedule a zone move.
    let moves = "quorune.rules.same_name_zone_moves";
    let same_name_battlefield =
        attr(py, moves, "SameNameZoneMoveScope")?.getattr("RETURN_BATTLEFIELD_PERMANENTS")?;
    let spec = same_name_battlefield.call_method0("spec")?;
    let selector = call(
        py,
        "dataclasses",
        "replace",
        (spec,),
        Some(&fields!(py, "same_name_target" => wanted)),
    )?;
    call(
        py,
        moves,
        "select_same_name_zone_rows",
        (host, selector, rows),
        None,
    )
}

fn select_relative<'py>(
    rows: &Value<'py>,
    spec: &Value<'py>,
    actor: &Value<'py>,
) -> PyResult<Value<'py>> {
    let py = rows.py();
    let target = spec.getattr("target_ref")?;
    let controlled = truth(&spec.getattr("target_must_be_controlled")?)?;
    let mut anchor = none(py);
    for row in rows.try_iter()? {
        let row = row?;
        if row.getattr("ref")?.eq(&target)? {
            anchor = row;
            break;
        }
    }
    if anchor.is_none() || (controlled && !anchor.getattr("controller")?.eq(actor)?) {
        return Err(range_error(
            py,
            "Relative-power destruction requires its current legal creature anchor",
        ));
    }
    let threshold = anchor.getattr("effective_power")?;
    let mut picked = Vec::new();
    for row in rows.try_iter()? {
        let row = row?;
        let power = row.getattr("effective_power")?;
        if !is_int(&power) {
            return Err(range_error(
                py,
                "Relative-power destruction requires exact current creature power",
            ));
        }
        if (controlled && power.lt(&threshold)?) || (!controlled && power.gt(&threshold)?) {
            picked.push(row);
        }
    }
    tuple(py, &picked)
}

pub(super) fn nonland_nontoken_query(py: Python<'_>) -> PyResult<Value<'_>> {
    call(
        py,
        QUERY,
        "ObjectQuerySpec",
        (),
        Some(
            &fields!(py, "zones" => ("battlefield",), "excluded_types" => ("land",), "token" => false),
        ),
    )
}

pub(super) fn source_excluding_nonland_nontoken_set(py: Python<'_>) -> PyResult<Value<'_>> {
    let query = nonland_nontoken_query(py)?;
    call(
        py,
        AFFECTED,
        "AffectedPermanentSetSpec",
        (),
        Some(&fields!(py, "query" => query, "exclude_source" => true)),
    )
}

fn source_exclusion<'py>(value: &Value<'py>, resolved: bool) -> PyResult<Value<'py>> {
    let py = value.py();
    let fields = dict_copy(value)?;
    if resolved {
        for key in ["reason", "_replacement_selections"] {
            fields.call_method1("pop", (key, py.None()))?;
        }
    }
    if !exact_fields(fields.as_any(), &["op", "source", "set", SOURCE_EXCLUSION])?
        || !get(value, "op")?.eq("destroy_all")?
        || !exact_int(&get(value, SOURCE_EXCLUSION)?, 1)?
    {
        return Err(error(
            "Source-incarnation destruction requires its exact fixed-set instruction",
        ));
    }
    let spec = attr(py, AFFECTED, "AffectedPermanentSetSpec")?
        .call_method1("from_dict", (get(value, "set")?,))?;
    if !spec.eq(attr(py, RULES, "SOURCE_INCARNATION_EXCLUDING_SET")?)?
        && !spec.eq(attr(py, RULES, "OTHER_CREATURES_SET")?)?
        && !spec.eq(source_excluding_nonland_nontoken_set(py)?)?
    {
        return Err(error(
            "Source-incarnation destruction requires a supported battlefield set",
        ));
    }
    let source = get(value, "source")?;
    if !resolved && !source.eq("$source.zone_object")? {
        return Err(error(
            "Source-incarnation destruction requires the original battlefield object",
        ));
    }
    if resolved && source.is_none() {
        return call(
            py,
            "dataclasses",
            "replace",
            (spec,),
            Some(&fields!(py, "exclude_source" => false)),
        );
    }
    if !exact_text(&source)? {
        return Err(error(
            "Source-incarnation destruction requires a resolved public reference",
        ));
    }
    Ok(spec)
}

fn enchanted(query: &Value<'_>) -> PyResult<bool> {
    truth(&call(
        query.py(),
        "quorune.attachment_destruction_model",
        "uses_enchanted_permanent_state",
        (query,),
        None,
    )?)
}

fn qualification<'py>(query: &Value<'py>) -> PyResult<Value<'py>> {
    let py = query.py();
    let commander = !query.getattr("commander")?.is_none();
    let required = call(py, QUERY, "object_query_capabilities", (query,), None)?;
    let mut caps = values(&required)?;
    let state = query.getattr("state_predicate")?;
    let subtypes = query.getattr("subtypes_all")?;
    let advanced = commander
        || !query.getattr("numeric_characteristic")?.is_none()
        || truth(&query.getattr("colors_none")?)?
        || truth(&query.getattr("excluded_supertypes")?)?
        || truth(&query.getattr("any_of")?)?
        || query.getattr("excluded_subtypes")?.contains("aura")?
        || enchanted(query)?
        || subtypes.contains("aura")?
        || subtypes.contains("equipment")?;
    if advanced {
        caps.push(attr(py, RULES, "QUALIFIED_DESTRUCTION_CAPABILITY")?);
    }
    if commander {
        caps.push(string(py, "state_query.commander.designation"));
    }
    if !state.is_none() && truth(&state.getattr("entered_this_turn")?)? {
        caps.push(attr(
            py,
            "quorune.rules.permanent_predicate_capability_shapes",
            "PUBLIC_PERMANENT_STATE_CAPABILITY",
        )?);
    }
    let ordered = call(py, "builtins", "sorted", (PySet::new(py, caps)?,), None)?;
    tuple(py, &values(&ordered)?)
}

#[pyclass]
pub(crate) struct QualifiedDestruction;

#[pymethods]
impl QualifiedDestruction {
    #[staticmethod]
    fn matching_names<'py>(
        host: &Value<'py>,
        anchor: &Value<'py>,
        rows: &Value<'py>,
    ) -> PyResult<Value<'py>> {
        matching_names(host, anchor, rows)
    }

    #[staticmethod]
    fn contains_literal_name(rows: &Value<'_>, name: &str) -> PyResult<bool> {
        for row in rows.try_iter()? {
            if row?.getattr("public_rules_names")?.contains(name)? {
                return Ok(true);
            }
        }
        Ok(false)
    }

    #[staticmethod]
    fn init_combat<'py>(
        instance: &Value<'py>,
        value: &Value<'py>,
        controllers: &Value<'py>,
    ) -> PyResult<()> {
        init_combat(instance, value, controllers)
    }
    #[staticmethod]
    #[pyo3(signature = (instance, kind, first, second, restriction=None))]
    fn init_targeted<'py>(
        instance: &Value<'py>,
        kind: &str,
        first: &Value<'py>,
        second: &Value<'py>,
        restriction: Option<&Value<'py>>,
    ) -> PyResult<()> {
        init_targets(instance, kind, first, second, restriction)
    }
    #[staticmethod]
    fn set_to_dict<'py>(instance: &Value<'py>, kind: &str) -> PyResult<Value<'py>> {
        wire_set(instance, kind)
    }
    #[staticmethod]
    fn set_from_dict<'py>(
        class: &Value<'py>,
        value: &Value<'py>,
        kind: &str,
    ) -> PyResult<Value<'py>> {
        read_set(class, value, kind)
    }
    #[staticmethod]
    fn kind_is(value: &Value<'_>, kind: &str) -> PyResult<bool> {
        kind_is(value, kind)
    }
    #[staticmethod]
    fn target_schema<'py>(py: Python<'py>, kind: &str, controlled: bool) -> PyResult<Value<'py>> {
        target_schema(py, kind, controlled)
    }
    #[staticmethod]
    fn exact_effect<'py>(py: Python<'py>, kind: &str) -> PyResult<Value<'py>> {
        destruction_effect(&construct_kind(py, kind)?, &string(py, "$source"))
    }
    #[staticmethod]
    fn combat_damaged_controller_destruction_node_capabilities<'py>(
        effects: &Value<'py>,
        target: &Value<'py>,
    ) -> PyResult<Value<'py>> {
        combat_node(effects, target)
    }
    #[staticmethod]
    fn same_name_anchored_destruction_node_capabilities<'py>(
        effects: &Value<'py>,
        target: &Value<'py>,
        mechanics: &Value<'py>,
    ) -> PyResult<Value<'py>> {
        same_node(effects, target, mechanics)
    }
    #[staticmethod]
    fn combat_price(cost: &Value<'_>) -> PyResult<bool> {
        combat_price(cost)
    }
    #[staticmethod]
    fn program_dependencies<'py>(program: &Value<'py>, kind: &str) -> PyResult<Value<'py>> {
        program_deps(program, kind)
    }
    #[staticmethod]
    fn combat_program_is_closed(program: &Value<'_>) -> PyResult<bool> {
        let py = program.py();
        let deps = match program_deps(program, COMBAT) {
            Ok(deps) => deps,
            Err(err)
                if err.is_instance_of::<PyValueError>(py)
                    || err.is_instance_of::<PyTypeError>(py) =>
            {
                return Ok(false);
            }
            Err(err) => return Err(err),
        };
        if !truth(&deps)? {
            return Ok(false);
        }
        let active = program.getattr("capability_dependencies")?;
        for dep in deps.try_iter()? {
            if !active.contains(dep?)? {
                return Ok(false);
            }
        }
        Ok(true)
    }
    #[staticmethod]
    fn bind_combat<'py>(
        host: &Value<'py>,
        item: &Value<'py>,
        effect: &Value<'py>,
    ) -> PyResult<Value<'py>> {
        bind_combat(host, item, effect)
    }
    #[staticmethod]
    fn exact_instruction<'py>(value: &Value<'py>, bound: bool, kind: &str) -> PyResult<Value<'py>> {
        exact_instruction(value, bound, kind)
    }
    #[staticmethod]
    fn select_relative_rows<'py>(
        rows: &Value<'py>,
        spec: &Value<'py>,
        actor: &Value<'py>,
    ) -> PyResult<Value<'py>> {
        select_relative(rows, spec, actor)
    }
    #[staticmethod]
    fn select_same_name_rows<'py>(
        query: &Value<'py>,
        rows: &Value<'py>,
        spec: &Value<'py>,
        actor: &Value<'py>,
    ) -> PyResult<Value<'py>> {
        select_same(query, rows, spec, actor)
    }
    #[staticmethod]
    fn source_exclusion<'py>(value: &Value<'py>, resolved: bool) -> PyResult<Value<'py>> {
        source_exclusion(value, resolved)
    }
    #[staticmethod]
    fn qualified_destruction_capabilities<'py>(query: &Value<'py>) -> PyResult<Value<'py>> {
        qualification(query)
    }
    #[staticmethod]
    fn qualified_destruction_payload_dependencies<'py>(value: &Value<'py>) -> PyResult<Value<'py>> {
        let py = value.py();
        if !get(value, "op")?.eq("destroy_all")? {
            return tuple(py, &[]);
        }
        if value.contains(SOURCE_EXCLUSION)? {
            source_exclusion(value, false)?;
            return tuple(py, &[string(py, "permanent.destroy.fixed_set")]);
        }
        let set = get(value, "set")?;
        for (kind, dependency) in [
            (RELATIVE, "TARGET_RELATIVE_POWER_DESTRUCTION_DEPENDENCIES"),
            (SAME_NAME, "SAME_NAME_ANCHORED_DESTRUCTION_DEPENDENCIES"),
        ] {
            if kind_is(&set, kind)? {
                exact_instruction(value, false, kind)?;
                return attr(py, RULES, dependency);
            }
        }
        let missing_color = set.contains("missing_color_version")?;
        let spec =
            attr(py, AFFECTED, "AffectedPermanentSetSpec")?.call_method1("from_dict", (set,))?;
        if missing_color {
            if value.len()? != 3 || !get(value, "source")?.eq("$source")? {
                return Err(PyValueError::new_err(
                    "Color-deficiency destruction requires exact ordinary untargeted destruction",
                ));
            }
            return tuple(
                py,
                &[
                    string(py, "permanent.destroy.fixed_set"),
                    string(py, crate::color_deficiency_destruction_py::CAPABILITY),
                ],
            );
        }
        let query = spec.getattr("query")?;
        let deps = qualification(&query)?;
        if get(value, "regeneration_prohibited")?.is(&PyBool::new(py, true)) && enchanted(&query)? {
            let mut more = values(&deps)?;
            more.push(string(py, "permanent.destroy.regeneration_prohibition"));
            return tuple(py, &more);
        }
        Ok(deps)
    }
}
