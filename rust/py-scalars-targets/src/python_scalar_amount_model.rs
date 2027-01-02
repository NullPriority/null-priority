//! Validation and wire handling for the existing scalar amount dataclasses.

use pyo3::exceptions::{PyTypeError, PyValueError};
use pyo3::prelude::*;
use pyo3::types::{PyDict, PyInt, PyList, PyString, PyTuple};

use np_python_bridge::python_recursion::RecursiveCall;
use np_python_bridge::python_scalar_bridge::{
    Value, attr, call, dict_copy, exact_fields, exact_int, fields, get, map, query_amount_error,
    sequence, tuple, wrap_query_error,
};

const MODEL: &str = "quorune.scalar_effect_amount_model";
const HISTORY: &str = "quorune.public_history_query_model";
const SCALAR_KIND: &str = "scalar_effect_amount";
const WIRE_FIELDS: &[&str] = &[
    "kind",
    "schema_version",
    "origin",
    "characteristic",
    "history_fact",
    "coefficient",
    "binding_id",
];

fn fail(py: Python<'_>, reason: &str) -> PyResult<()> {
    Err(query_amount_error(py, reason))
}

fn typed_int(value: &Value<'_>) -> bool {
    value.get_type().is(&value.py().get_type::<PyInt>())
}

fn typed_text(value: &Value<'_>) -> bool {
    value.get_type().is(&value.py().get_type::<PyString>())
}

fn nonempty_text(value: &Value<'_>) -> PyResult<bool> {
    Ok(typed_text(value) && value.is_truthy()?)
}

fn member(value: &Value<'_>, choices: &[&str]) -> PyResult<bool> {
    for choice in choices {
        if value.eq(*choice)? {
            return Ok(true);
        }
    }
    Ok(false)
}

fn scalar_version(value: &Value<'_>) -> PyResult<u8> {
    if typed_int(value) {
        if let Ok(version) = value.extract::<u8>() {
            if (1..=22).contains(&version) {
                return Ok(version);
            }
        }
    }
    Err(query_amount_error(
        value.py(),
        "Unsupported scalar effect amount version",
    ))
}

fn valid_origin_version(
    version: u8,
    expected: u8,
    origin: &Value<'_>,
    enumeration: &Value<'_>,
    variant: &str,
    message: &str,
) -> PyResult<()> {
    if (version == expected) != origin.is(&enumeration.getattr(variant)?) {
        return fail(origin.py(), message);
    }
    Ok(())
}

fn validate_typed_history(
    query: &Value<'_>,
    coefficient: &Value<'_>,
    binding: &Value<'_>,
) -> PyResult<()> {
    let py = query.py();
    let message = "The scalar result requires a typed history count";
    if !query.is_instance(&attr(py, HISTORY, "PublicHistoryQuerySpec")?)? {
        return fail(py, message);
    }
    if query.getattr("is_opponent_threshold_query")?.is_truthy()? {
        if !coefficient.eq(1)? || !binding.is_none() {
            return fail(py, "An opponent threshold must be current and unscaled");
        }
    } else {
        let version = query.getattr("schema_version")?;
        let subtype_entry =
            version.eq(attr(py, HISTORY, "CONTROLLED_SUBTYPE_ENTRY_QUERY_VERSION")?)?;
        if subtype_entry && (!coefficient.eq(1)? || !binding.is_none()) {
            return fail(
                py,
                "Controlled subtype entry counts must be current and unscaled",
            );
        }
        let entry = subtype_entry
            || version.eq(attr(py, HISTORY, "NONTOKEN_CREATURE_ENTRY_QUERY_VERSION")?)?;
        if !(entry
            || member(
                &query.getattr("event")?,
                &["creature_died", "permanent_died"],
            )?)
            || !query.getattr("reduction")?.eq("count")?
        {
            return fail(py, message);
        }
    }
    Ok(())
}

fn validate_scalar(spec: &Value<'_>, history_facts: &Value<'_>) -> PyResult<()> {
    let py = spec.py();
    let version = scalar_version(&spec.getattr("schema_version")?)?;
    let origin = spec.getattr("origin")?;
    let enumeration = attr(py, MODEL, "ScalarAmountOrigin")?;
    let characteristic = spec.getattr("characteristic")?;
    let history_fact = spec.getattr("history_fact")?;
    let coefficient = spec.getattr("coefficient")?;
    let binding = spec.getattr("binding_id")?;
    let offset = spec.getattr("offset")?;
    let unscaled = coefficient.eq(1)? && binding.is_none();
    let stat = member(&characteristic, &["power", "toughness"])?;
    let mana_value = characteristic.eq("mana_value")?;
    let source = origin.is(&enumeration.getattr("SOURCE")?);

    valid_origin_version(
        version,
        20,
        &origin,
        &enumeration,
        "PAID_ACTIVATION_DAMAGE_MANA_VALUE",
        "Paid activation mana-value damage requires its explicit scalar version",
    )?;
    if version == 20 {
        if !(exact_int(&offset, 2)? || exact_int(&offset, 0)?) || !mana_value || !unscaled {
            return fail(
                py,
                "Paid activation mana-value damage requires a zero or two offset",
            );
        }
    } else if !offset.is_none() {
        return fail(py, "Existing scalar versions cannot carry a damage offset");
    }
    valid_origin_version(
        version,
        13,
        &origin,
        &enumeration,
        "PAID_ACTIVATION_CREATURE",
        "Paid activation stats require their explicit scalar version",
    )?;
    if version == 13 && (!stat || !binding.is_none()) {
        return fail(
            py,
            "Paid activation stats read one sealed power or toughness",
        );
    }
    valid_origin_version(
        version,
        15,
        &origin,
        &enumeration,
        "TARGET_GRAVEYARD_MANA_VALUE",
        "Graveyard-target mana value requires its explicit scalar version",
    )?;
    if version == 15 && (!mana_value || !unscaled) {
        return fail(
            py,
            "Graveyard-target amount reads one unscaled intrinsic mana value",
        );
    }
    valid_origin_version(
        version,
        16,
        &origin,
        &enumeration,
        "TARGET_CREATURE_POWER",
        "Target creature power requires its explicit scalar version",
    )?;
    if version == 16 && (!characteristic.eq("power")? || !unscaled) {
        return fail(
            py,
            "Target creature power requires one unscaled current power",
        );
    }
    valid_origin_version(
        version,
        11,
        &origin,
        &enumeration,
        "REFLEXIVE_PAID_CREATURE",
        "Reflexive paid power requires its explicit scalar version",
    )?;
    let subtype = spec.getattr("double_for_subtype")?;
    if version == 11 {
        if !characteristic.eq("power")? || !unscaled {
            return fail(py, "Reflexive paid damage reads one sealed power");
        }
        if !subtype.is_none()
            && !call(
                py,
                "quorune.creature_subtypes",
                "canonical_creature_subtype",
                (&subtype,),
                None,
            )?
            .eq(&subtype)?
        {
            return fail(
                py,
                "Reflexive damage multiplier requires a canonical creature subtype",
            );
        }
    } else if !subtype.is_none() {
        return fail(
            py,
            "Only reflexive paid power can carry a subtype multiplier",
        );
    }

    valid_origin_version(
        version,
        14,
        &origin,
        &enumeration,
        "UPKEEP_HAND_DIFFERENCE",
        "Upkeep hand difference requires its explicit scalar version",
    )?;
    let difference = spec.getattr("hand_difference")?;
    if version == 14 {
        if !unscaled
            || !difference.is_instance(&attr(
                py,
                "quorune.upkeep_hand_difference_model",
                "UpkeepHandDifferenceSpec",
            )?)?
        {
            return fail(
                py,
                "Upkeep hand difference reads one current uncached public hand count",
            );
        }
    } else if !difference.is_none() {
        return fail(
            py,
            "Legacy scalar versions cannot carry an upkeep hand difference",
        );
    }
    valid_origin_version(
        version,
        12,
        &origin,
        &enumeration,
        "PAID_SACRIFICE_MANA_VALUE",
        "Paid sacrifice mana value requires its explicit scalar version",
    )?;
    if version == 12 && (!mana_value || !unscaled) {
        return fail(py, "Paid sacrifice amounts read one sealed mana value");
    }
    valid_origin_version(
        version,
        17,
        &origin,
        &enumeration,
        "PAID_REVEALED_CREATURE",
        "Paid reveal amounts require their explicit scalar version",
    )?;
    if version == 17
        && (!(mana_value || characteristic.eq("power")?)
            || !binding.is_none()
            || (!coefficient.eq(1)? && !coefficient.eq(-1)?)
            || (characteristic.eq("power")? && !coefficient.eq(1)?))
    {
        return fail(py, "Paid reveal amounts read one bound mana value or power");
    }
    valid_origin_version(
        version,
        10,
        &origin,
        &enumeration,
        "HISTORY_COUNT",
        "History counts require their explicit scalar version",
    )?;
    let history_count = spec.getattr("history_count")?;
    if version == 10 {
        validate_typed_history(&history_count, &coefficient, &binding)?;
    } else if !history_count.is_none() {
        return fail(py, "This scalar origin cannot carry a history count");
    }
    valid_origin_version(
        version,
        9,
        &origin,
        &enumeration,
        "PAID_SACRIFICE_CREATURE",
        "Paid sacrifice stats require their explicit scalar version",
    )?;
    if version == 9 && (!stat || !binding.is_none()) {
        return fail(
            py,
            "Paid sacrifice amounts read a sealed power or toughness",
        );
    }
    valid_origin_version(
        version,
        8,
        &origin,
        &enumeration,
        "CAST_SPELL_MANA_VALUE",
        "Cast spell mana value requires its explicit scalar version",
    )?;
    if version == 8 && !mana_value {
        return fail(py, "Cast spell scalar reads only its committed mana value");
    }
    valid_origin_version(
        version,
        6,
        &origin,
        &enumeration,
        "CAST_MANA_COLOR_COUNT",
        "Spent mana colors require their explicit scalar version",
    )?;
    valid_origin_version(
        version,
        5,
        &origin,
        &enumeration,
        "MULTIKICKER_COUNT",
        "Multikicker count requires its explicit scalar version",
    )?;
    let multikicker = spec.getattr("multikicker")?;
    if version == 5 {
        if !multikicker.is_instance(&attr(
            py,
            "quorune.multikicker_model",
            "FixedManaMultikickerSpec",
        )?)? {
            return fail(
                py,
                "Multikicker count requires its linked fixed cost instance",
            );
        }
    } else if !multikicker.is_none() {
        return fail(
            py,
            "Other scalar origins cannot carry a Multikicker instance",
        );
    }

    valid_origin_version(
        version,
        22,
        &origin,
        &enumeration,
        "TARGET_HAND_EXCESS",
        "An opposing hand difference requires its explicit scalar version",
    )?;
    if version == 22 && !unscaled {
        return fail(py, "An opposing hand difference must be unscaled and live");
    }
    if matches!(version, 4 | 7) != origin.is(&enumeration.getattr("TARGET_HAND_COUNT")?) {
        return fail(py, "Target hand count requires its explicit scalar version");
    }
    let group = spec.getattr("target_group")?;
    if version == 7 {
        let valid = typed_text(&group)
            && group
                .extract::<String>()?
                .strip_prefix("target_")
                .is_some_and(|digits| {
                    !digits.is_empty() && digits.bytes().all(|digit| digit.is_ascii_digit())
                });
        if !valid {
            return fail(py, "Scoped hand count requires one canonical target group");
        }
    } else if !group.is_none() {
        return fail(py, "Legacy scalar amounts cannot carry a target group");
    }
    valid_origin_version(
        version,
        3,
        &origin,
        &enumeration,
        "PUBLIC_AGGREGATE",
        "Aggregate scalar origin requires its explicit version",
    )?;
    let aggregate = spec.getattr("aggregate")?;
    if version == 3 {
        if !aggregate.is_instance(&attr(
            py,
            "quorune.public_characteristic_aggregate_model",
            "PublicCharacteristicAggregateSpec",
        )?)? {
            return fail(py, "Aggregate scalar requires its typed public query");
        }
        if aggregate.getattr("schema_version")?.eq(3)? && !unscaled {
            return fail(
                py,
                "Other permanent mana value requires an unscaled resolution amount",
            );
        }
    } else if !aggregate.is_none() {
        return fail(py, "Legacy scalar amounts cannot carry an aggregate");
    }

    let counter = spec.getattr("counter_name")?;
    if version == 2 {
        if !source || !characteristic.is_none() || !history_fact.is_none() {
            return fail(py, "Counter scalar requires only its source origin");
        }
        if !typed_text(&counter)
            || !call(
                py,
                "quorune.counter_names",
                "normalized_counter_name",
                (&counter,),
                None,
            )?
            .eq(&counter)?
        {
            return fail(py, "Counter scalar requires a canonical counter name");
        }
    } else if !counter.is_none() {
        return fail(py, "Legacy scalar amounts do not carry counters");
    }
    if matches!(version, 18 | 21)
        && (!source || !characteristic.is_none() || !typed_int(&coefficient) || !unscaled)
    {
        return fail(py, "Counter quantities require an unscaled source count");
    }
    if version == 19
        && (!source || !characteristic.is_none() || !typed_int(&coefficient) || !unscaled)
    {
        return fail(
            py,
            "The mutation count requires an unscaled source composition reference",
        );
    }
    if !origin.is_instance(&enumeration)? {
        return fail(py, "Scalar amount requires a typed origin");
    }
    if !typed_int(&coefficient) || !matches!(coefficient.extract::<i64>(), Ok(-2 | -1 | 1 | 2)) {
        return fail(
            py,
            "Scalar result coefficient is outside the closed vocabulary",
        );
    }
    if !binding.is_none() && !nonempty_text(&binding)? {
        return fail(py, "Scalar declaration identity must be nonempty");
    }
    let numeric = member(
        &origin.getattr("value")?,
        &[
            "source_characteristic",
            "target_characteristic",
            "event_object_characteristic",
            "committed_cast_spell_mana_value",
            "paid_sacrifice_creature_stat",
            "reflexive_paid_creature_stat",
            "paid_activation_creature_stat",
            "paid_activation_damage_mana_value",
            "paid_sacrifice_mana_value",
            "paid_revealed_creature_characteristic",
            "target_graveyard_mana_value",
            "target_creature_power",
        ],
    )?;
    let counter_origin = matches!(version, 2 | 18 | 19 | 21);
    if !counter_origin && numeric != (typed_text(&characteristic) && (stat || mana_value)) {
        return fail(py, "Scalar characteristic does not match its origin");
    }
    if (!numeric || counter_origin) && !characteristic.is_none() {
        return fail(py, "This scalar origin has no characteristic");
    }
    if origin.is(&enumeration.getattr("HISTORY")?) {
        if !typed_text(&history_fact) || !history_facts.contains(&history_fact)? {
            return fail(py, "Scalar history fact is unsupported");
        }
    } else if !history_fact.is_none() {
        return fail(py, "Only history amounts carry a history fact");
    }
    Ok(())
}

fn extra_wire_field(version: u8) -> Option<&'static str> {
    match version {
        2 => Some("counter_name"),
        3 => Some("aggregate"),
        5 => Some("multikicker"),
        7 => Some("target_group"),
        10 => Some("history_count"),
        11 => Some("double_for_subtype"),
        14 => Some("hand_difference"),
        20 => Some("offset"),
        _ => None,
    }
}

fn serialize_extra(field: &str) -> bool {
    matches!(
        field,
        "aggregate" | "multikicker" | "history_count" | "hand_difference"
    )
}

fn producer_identity<'py>(spec: &Value<'py>) -> PyResult<Bound<'py, PyDict>> {
    let py = spec.py();
    let version = scalar_version(&spec.getattr("schema_version")?)?;
    let wire = fields!(py, "origin" => spec.getattr("origin")?.getattr("value")?,
                       "characteristic" => spec.getattr("characteristic")?, "history_fact" => spec.getattr("history_fact")?);
    if let Some(field) = extra_wire_field(version) {
        let value = spec.getattr(field)?;
        wire.set_item(
            field,
            if serialize_extra(field) {
                value.call_method0("to_dict")?
            } else {
                value
            },
        )?;
    }
    Ok(wire)
}

fn decode_scalar<'py>(class: &Value<'py>, wire: &Value<'py>) -> PyResult<Value<'py>> {
    let py = wire.py();
    let bad_fields = || query_amount_error(py, "Scalar amount fields are incomplete or unknown");
    if !map(wire)? {
        return Err(bad_fields());
    }
    let version = get(wire, "schema_version")?
        .extract::<u8>()
        .unwrap_or_default();
    let extra = extra_wire_field(version);
    let mut expected = WIRE_FIELDS.to_vec();
    expected.extend(extra);
    if !exact_fields(wire, &expected)? || !get(wire, "kind")?.eq(SCALAR_KIND)? {
        return Err(bad_fields());
    }
    let origin = match attr(py, MODEL, "ScalarAmountOrigin")?.call1((wire.get_item("origin")?,)) {
        Ok(origin) => origin,
        Err(error)
            if error.is_instance_of::<PyTypeError>(py)
                || error.is_instance_of::<PyValueError>(py) =>
        {
            return Err(wrap_query_error(
                py,
                error,
                Some("Scalar amount origin is unsupported"),
            ));
        }
        Err(error) => return Err(error),
    };
    let decode = || {
        let kwargs = PyDict::new(py);
        kwargs.set_item("origin", origin)?;
        for field in [
            "characteristic",
            "history_fact",
            "coefficient",
            "binding_id",
            "schema_version",
        ] {
            kwargs.set_item(field, wire.get_item(field)?)?;
        }
        if let Some(field) = extra {
            let value = wire.get_item(field)?;
            let decoded = match field {
                "aggregate" => attr(
                    py,
                    "quorune.public_characteristic_aggregate_model",
                    "PublicCharacteristicAggregateSpec",
                )?
                .call_method1("from_dict", (value,))?,
                "multikicker" => attr(py, "quorune.multikicker_model", "FixedManaMultikickerSpec")?
                    .call_method1("from_dict", (value,))?,
                "history_count" => attr(py, HISTORY, "PublicHistoryQuerySpec")?
                    .call_method1("from_dict", (value,))?,
                "hand_difference" => attr(
                    py,
                    "quorune.upkeep_hand_difference_model",
                    "UpkeepHandDifferenceSpec",
                )?
                .call_method1("from_dict", (value,))?,
                _ => value,
            };
            kwargs.set_item(field, decoded)?;
        }
        class.call((), Some(&kwargs))
    };
    match decode() {
        Ok(value) => Ok(value),
        Err(error)
            if error.is_instance_of::<PyTypeError>(py)
                || error.is_instance_of::<PyValueError>(py) =>
        {
            Err(wrap_query_error(py, error, None))
        }
        Err(error) => Err(error),
    }
}

fn referenced_capabilities<'py>(spec: &Value<'py>) -> PyResult<Value<'py>> {
    let py = spec.py();
    let version = scalar_version(&spec.getattr("schema_version")?)?;
    let role: String = spec.getattr("origin")?.getattr("value")?.extract()?;
    let fact = spec.getattr("history_fact")?;
    let history_count = spec.getattr("history_count")?;
    let aggregate = spec.getattr("aggregate")?;
    let mut capabilities = Vec::<String>::new();
    if !history_count.is_none() {
        capabilities.extend(
            history_count
                .getattr("capability_dependencies")?
                .extract::<Vec<String>>()?,
        )
    }
    let token_fact = attr(py, HISTORY, "TOKEN_CREATION_FACT")?;
    let other_cast = fact.eq(attr(py, MODEL, "OTHER_CAST_MANA_VALUE_FACT")?)?;
    if fact.eq(attr(py, MODEL, "CONTROLLER_DAMAGE_RECEIVED_FACT")?)?
        || fact.eq(token_fact)?
        || other_cast
    {
        capabilities.push(attr(py, HISTORY, "PUBLIC_HISTORY_QUERY_CAPABILITY")?.extract()?);
    }
    if other_cast {
        capabilities.push(attr(py, MODEL, "OTHER_CAST_MANA_VALUE_CAPABILITY")?.extract()?)
    }
    if fact.eq(attr(py, MODEL, "CONTROLLER_EXCESS_DRAWS_FACT")?)? {
        capabilities.push("zone.draw.library_to_hand".into())
    }
    let version_capability = match version {
        18 => Some("SOURCE_COUNTER_KIND_COUNT_CAPABILITY"),
        19 => Some("SOURCE_MUTATION_COUNT_CAPABILITY"),
        21 => Some("SACRIFICED_SOURCE_COUNTER_TOTAL_CAPABILITY"),
        _ => None,
    };
    let origin_capability = match role.as_str() {
        "paid_activation_damage_mana_value" => Some("PAID_ACTIVATION_DAMAGE_MANA_VALUE_CAPABILITY"),
        "target_graveyard_mana_value" => Some("GRAVEYARD_TARGET_MANA_VALUE_CAPABILITY"),
        "target_creature_power" => Some("TARGET_CREATURE_POWER_CAPABILITY"),
        "paid_revealed_creature_characteristic" => Some("PAID_REVEALED_CREATURE_CAPABILITY"),
        "upkeep_participant_hand_difference" => Some("UPKEEP_HAND_DIFFERENCE_CAPABILITY"),
        _ => None,
    };
    for field in [version_capability, origin_capability]
        .into_iter()
        .flatten()
    {
        capabilities.push(attr(py, MODEL, field)?.extract()?);
    }
    if role == "controller_commander_cast_count" {
        capabilities.push(
            attr(
                py,
                "quorune.commander_cast_count_model",
                "COMMANDER_CAST_COUNT_CAPABILITY",
            )?
            .extract()?,
        );
    }
    if role == "controller_speed" {
        capabilities
            .push(attr(py, "quorune.rules.player_speed_model", "SPEED_CAPABILITY")?.extract()?);
    }
    if role == "committed_cast_spell_x_value" {
        capabilities.push("trigger.event.normalized_spell_cast".into());
    }
    if !aggregate.is_none() {
        if aggregate.getattr("schema_version")?.eq(3)? {
            capabilities.push("damage.batch.fixed_set".into())
        }
        capabilities.extend(
            aggregate
                .getattr("capability_dependencies")?
                .extract::<Vec<String>>()?,
        );
    }
    capabilities.sort_unstable();
    capabilities.dedup();
    Ok(PyTuple::new(py, capabilities)?.into_any())
}

fn collect_specs<'py>(
    value: &Value<'py>,
    class: &Value<'py>,
    collected: &mut Vec<Value<'py>>,
) -> PyResult<()> {
    let _guard = RecursiveCall::enter(value.py(), c" while reading scalar amount descriptors")?;
    if map(value)? {
        if get(value, "kind")?.eq(SCALAR_KIND)? {
            collected.push(decode_scalar(class, value)?);
        } else {
            for child in value.call_method0("values")?.try_iter()? {
                collect_specs(&child?, class, collected)?
            }
        }
    } else if sequence(value) {
        for child in value.try_iter()? {
            collect_specs(&child?, class, collected)?
        }
    }
    Ok(())
}

fn scoped_value<'py>(value: &Value<'py>, scope: &str) -> PyResult<Value<'py>> {
    let py = value.py();
    let _guard = RecursiveCall::enter(py, c" while scoping scalar amount descriptors")?;
    if map(value)? {
        let result = PyDict::new(py);
        for pair in value.call_method0("items")?.try_iter()? {
            let pair = pair?;
            result.set_item(pair.get_item(0)?, scoped_value(&pair.get_item(1)?, scope)?)?;
        }
        if let (Some(kind), Some(binding)) =
            (result.get_item("kind")?, result.get_item("binding_id")?)
        {
            if kind.eq(SCALAR_KIND)? && binding.is_truthy()? {
                result.set_item(
                    "binding_id",
                    format!("{scope}:{}", binding.str()?.to_str()?),
                )?;
            }
        }
        return Ok(result.into_any());
    }
    if sequence(value) {
        let children = value
            .try_iter()?
            .map(|child| scoped_value(&child?, scope))
            .collect::<PyResult<Vec<_>>>()?;
        return value.get_type().call1((PyList::new(py, children)?,));
    }
    Ok(value.clone())
}

fn snapshot_fields(
    kind: &str,
) -> Option<(
    &'static [&'static str],
    Option<&'static str>,
    &'static str,
    &'static str,
)> {
    match kind {
        "stats" => Some((
            &["schema_version", "logical_object_id", "power", "toughness"],
            Some("decode_paid_creature_stat_snapshot"),
            "Paid sacrifice requires a creature incarnation and exact signed stats",
            "Paid sacrifice stats are unavailable or malformed",
        )),
        "mana" => Some((
            &["schema_version", "logical_object_id", "mana_value"],
            Some("decode_paid_sacrifice_mana_value_snapshot"),
            "Paid sacrifice requires an incarnation and exact mana value",
            "Paid sacrifice mana value is unavailable or malformed",
        )),
        "reveal" => Some((
            &[
                "schema_version",
                "stack_ref",
                "logical_object_id",
                "mana_value",
                "power",
            ],
            None,
            "Paid reveal requires a stack, hand incarnation, and exact characteristics",
            "Paid reveal characteristics are unavailable or malformed",
        )),
        _ => None,
    }
}

#[pyclass]
pub(crate) struct ScalarAmountDescriptor;

#[pymethods]
impl ScalarAmountDescriptor {
    #[staticmethod]
    fn validate(spec: &Value<'_>, history_facts: &Value<'_>) -> PyResult<()> {
        validate_scalar(spec, history_facts)
    }

    #[staticmethod]
    fn producer_identity<'py>(spec: &Value<'py>) -> PyResult<Bound<'py, PyDict>> {
        producer_identity(spec)
    }

    #[staticmethod]
    fn to_dict<'py>(spec: &Value<'py>) -> PyResult<Bound<'py, PyDict>> {
        let wire = fields!(spec.py(), "kind" => SCALAR_KIND, "schema_version" => spec.getattr("schema_version")?);
        wire.call_method1("update", (producer_identity(spec)?,))?;
        wire.set_item("coefficient", spec.getattr("coefficient")?)?;
        wire.set_item("binding_id", spec.getattr("binding_id")?)?;
        Ok(wire)
    }

    #[staticmethod]
    fn referenced_quantity_capabilities<'py>(spec: &Value<'py>) -> PyResult<Value<'py>> {
        referenced_capabilities(spec)
    }

    #[staticmethod]
    fn history_count_capabilities<'py>(spec: &Value<'py>) -> PyResult<Value<'py>> {
        let count = spec.getattr("history_count")?;
        if count.is_none() {
            tuple(spec.py(), &[])
        } else {
            count.getattr("capability_dependencies")
        }
    }

    #[staticmethod]
    fn reads_source_counters(spec: &Value<'_>) -> PyResult<bool> {
        let version = spec.getattr("schema_version")?;
        Ok(!spec.getattr("counter_name")?.is_none() || version.eq(18)? || version.eq(21)?)
    }

    #[staticmethod]
    fn reads_source_mutation_count(spec: &Value<'_>) -> PyResult<bool> {
        spec.getattr("schema_version")?.eq(19)
    }

    #[staticmethod]
    fn from_dict<'py>(class: &Value<'py>, wire: &Value<'py>) -> PyResult<Value<'py>> {
        decode_scalar(class, wire)
    }

    #[staticmethod]
    fn scalar_amount_specs<'py>(value: &Value<'py>, class: &Value<'py>) -> PyResult<Value<'py>> {
        let mut result = Vec::new();
        collect_specs(value, class, &mut result)?;
        tuple(value.py(), &result)
    }

    #[staticmethod]
    fn scope_scalar_amount_bindings<'py>(
        value: &Value<'py>,
        source_scope: &str,
    ) -> PyResult<Value<'py>> {
        scoped_value(value, source_scope)
    }

    #[staticmethod]
    fn direct_player_amount_target_is_closed(schema: &Value<'_>) -> PyResult<bool> {
        if !map(schema)? {
            return Ok(false);
        }
        for field in schema.try_iter()? {
            if !member(
                &field?,
                &["zones", "categories", "count", "player_relation"],
            )? {
                return Ok(false);
            }
        }
        let field = PyList::new(schema.py(), ["player"])?;
        Ok(get(schema, "zones")?.eq(&field)?
            && get(schema, "categories")?.eq(field)?
            && exact_int(&get(schema, "count")?, 1)?
            && member(
                &schema.call_method1("get", ("player_relation", "any"))?,
                &["any", "opponent"],
            )?)
    }

    #[staticmethod]
    fn validate_snapshot(value: &Value<'_>, kind: &str) -> PyResult<()> {
        let py = value.py();
        let (_, _, message, _) = snapshot_fields(kind)
            .ok_or_else(|| query_amount_error(py, "Unknown scalar snapshot kind"))?;
        if !nonempty_text(&value.getattr("logical_object_id")?)?
            || !exact_int(&value.getattr("schema_version")?, 1)?
        {
            return fail(py, message);
        }
        if kind == "stats" {
            if !typed_int(&value.getattr("power")?) || !typed_int(&value.getattr("toughness")?) {
                return fail(py, message);
            }
            return Ok(());
        }
        let mana = value.getattr("mana_value")?;
        if !typed_int(&mana) || mana.lt(0)? {
            return fail(py, message);
        }
        if kind == "reveal" {
            let power = value.getattr("power")?;
            if !nonempty_text(&value.getattr("stack_ref")?)?
                || (!power.is_none() && !typed_int(&power))
            {
                return fail(py, message);
            }
        }
        Ok(())
    }

    #[staticmethod]
    fn snapshot_to_dict<'py>(value: &Value<'py>, kind: &str) -> PyResult<Bound<'py, PyDict>> {
        let py = value.py();
        let (fields, _, _, _) = snapshot_fields(kind)
            .ok_or_else(|| query_amount_error(py, "Unknown scalar snapshot kind"))?;
        let result = PyDict::new(py);
        for &field in fields {
            result.set_item(field, value.getattr(field)?)?
        }
        Ok(result)
    }

    #[staticmethod]
    fn snapshot_from_dict<'py>(
        class: &Value<'py>,
        wire: &Value<'py>,
        kind: &str,
        generated: bool,
    ) -> PyResult<Value<'py>> {
        let py = wire.py();
        let (fields, decoder, _, message) = snapshot_fields(kind)
            .ok_or_else(|| query_amount_error(py, "Unknown scalar snapshot kind"))?;
        if generated {
            if let Some(decoder) = decoder {
                let decoded = call(
                    py,
                    "quorune.native_rules",
                    "translated_wire",
                    (decoder, wire),
                    None,
                )?;
                if !decoded.is_none() {
                    return class.call((), Some(&dict_copy(&decoded)?));
                }
            }
        }
        if !map(wire)? || !exact_fields(wire, fields)? {
            return Err(query_amount_error(py, message));
        }
        class.call((), Some(&dict_copy(wire)?))
    }
}
