//! Typed activation prices and bounded public reduction descriptors.

use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use pyo3::types::{PyBool, PyDict, PyInt, PySet, PyString, PyTuple};

use crate::python_activation_price_compiler::ROOM_SCOPE;
use np_python_bridge::python_scalar_bridge::{
    Value, attr, call, dict_copy, exact_fields, exact_int, fields, get, map, string, truth, tuple,
    values,
};

const MODEL: &str = "quorune.activation_cost_modifiers";
const QUERY: &str = "quorune.object_predicate";
const CHAR: &str = "quorune.characteristic_fragments";
const STATE: &str = "quorune.continuous_conditions";
const POWER: &str = "quorune.power_up_model";
const IMMUTABLE: &str = "quorune.replacement.immutable";

fn error(message: &str) -> PyErr {
    PyValueError::new_err(message.to_owned())
}

fn integer(value: &Value<'_>) -> bool {
    value.get_type().is(&value.py().get_type::<PyInt>())
}
fn text(value: &Value<'_>) -> bool {
    value.get_type().is(&value.py().get_type::<PyString>())
}
fn boolean(value: &Value<'_>) -> bool {
    value.get_type().is(&value.py().get_type::<PyBool>())
}
fn obj_is(value: &Value<'_>, module: &str, class: &str) -> PyResult<bool> {
    value.is_instance(&attr(value.py(), module, class)?)
}
fn model_is(value: &Value<'_>, class: &str) -> PyResult<bool> {
    obj_is(value, MODEL, class)
}

fn one_of(value: &Value<'_>, choices: &[&str]) -> PyResult<bool> {
    for item in choices {
        if value.eq(*item)? {
            return Ok(true);
        }
    }
    Ok(false)
}

fn enum_is(value: &Value<'_>, module: &str, class: &str, name: &str) -> PyResult<bool> {
    Ok(value.is(&attr(value.py(), module, class)?.getattr(name)?))
}

fn freeze<'py>(value: &Value<'py>) -> PyResult<Value<'py>> {
    call(value.py(), IMMUTABLE, "FrozenMap", (value,), None)
}
fn set_field(value: &Value<'_>, field: &str, new: &Value<'_>) -> PyResult<()> {
    attr(value.py(), "builtins", "object")?.call_method1("__setattr__", (value, field, new))?;
    Ok(())
}

fn reduce_mana<'py>(requirements: &Value<'py>, gains: &Value<'py>) -> PyResult<Value<'py>> {
    call(
        requirements.py(),
        POWER,
        "reduce_power_up_requirements",
        (requirements, gains),
        None,
    )
}

fn reduce_empty<'py>(requirements: &Value<'py>) -> PyResult<Value<'py>> {
    reduce_mana(requirements, PyDict::new(requirements.py()).as_any())
}

fn scope(value: &Value<'_>, name: &str) -> PyResult<bool> {
    enum_is(
        &value.getattr("scope")?,
        CHAR,
        "CharacteristicQuantityScope",
        name,
    )
}

fn controlled_count(quantity: &Value<'_>) -> PyResult<bool> {
    if !obj_is(quantity, CHAR, "CharacteristicQuantitySpec")?
        || !quantity.getattr("schema_version")?.eq(1)?
        || !scope(quantity, "CONTROLLER_ZONE")?
        || truth(&quantity.getattr("exclude_attached_object")?)?
    {
        return Ok(false);
    }
    let filter = quantity.getattr("query")?;
    Ok(!filter.is_none() && filter.getattr("zones")?.eq(("battlefield",))?)
}

fn check_condition(value: &Value<'_>, family: &str) -> PyResult<bool> {
    enum_is(
        &value.getattr("kind")?,
        STATE,
        "FixedPublicStateConditionKind",
        family,
    )
}

fn validate_conditional(value: &Value<'_>) -> PyResult<()> {
    let generic = value.getattr("generic")?;
    if !integer(&generic) || !generic.gt(0)? {
        return Err(error(
            "Conditional activation reduction requires positive generic mana",
        ));
    }
    let condition = value.getattr("condition")?;
    if !obj_is(&condition, STATE, "FixedPublicStateConditionSpec")?
        || !(check_condition(&condition, "CONTROLLER_TURN")?
            || (check_condition(&condition, "QUERY_COUNT_AT_LEAST")?
                && controlled_count(&condition.getattr("quantity")?)?)
            || (check_condition(&condition, "PUBLIC_FACT_AT_LEAST")?
                && enum_is(
                    &condition.getattr("fact")?,
                    STATE,
                    "FixedPublicStateFact",
                    "CONTROLLER_GRAVEYARD_DISTINCT_MANA_VALUES",
                )?))
    {
        return Err(error(
            "Conditional activation reduction requires a closed current public condition",
        ));
    }
    Ok(())
}

fn nonbasic_threshold<'py>(py: Python<'py>) -> PyResult<Value<'py>> {
    call(
        py,
        QUERY,
        "ObjectQuerySpec",
        (),
        Some(&fields!(py,
        "zones" => ("battlefield",), "types_all" => ("land",), "excluded_supertypes" => ("basic",))),
    )
}

fn validate_opposing(value: &Value<'_>) -> PyResult<()> {
    let generic = value.getattr("generic")?;
    let min = value.getattr("minimum")?;
    if !integer(&generic)
        || generic.lt(1)?
        || !integer(&min)
        || min.lt(1)?
        || min.gt(10)?
        || !value
            .getattr("opponent_controlled_query")?
            .eq(nonbasic_threshold(value.py())?)?
    {
        return Err(error(
            "Opponent activation reduction requires its closed nonbasic-land threshold",
        ));
    }
    Ok(())
}

fn any_colors(price: &Value<'_>) -> PyResult<bool> {
    for key in attr(price.py(), POWER, "MANA_KEYS")?.try_iter()?.skip(1) {
        if truth(&price.get_item(key?)?)? {
            return Ok(true);
        }
    }
    Ok(false)
}

fn validate_public_adjustment(value: &Value<'_>) -> PyResult<()> {
    let py = value.py();
    let mana = reduce_empty(&value.getattr("mana")?)?;
    let mut has_price = false;
    for amount in mana.call_method0("values")?.try_iter()? {
        if truth(&amount?)? {
            has_price = true;
            break;
        }
    }
    if !has_price {
        return Err(error(
            "Ability-local adjustment requires positive ordinary mana",
        ));
    }
    let direction = value.getattr("direction")?;
    let condition = value.getattr("condition")?;
    let quantity = value.getattr("quantity")?;
    if direction.eq("reduce")? {
        if !quantity.is_none()
            || !obj_is(&condition, STATE, "FixedPublicStateConditionSpec")?
            || !(check_condition(&condition, "CONTROLLER_HAND_COUNT_AT_LEAST")?
                || check_condition(&condition, "CONTROLLER_HAND_COUNT_AT_MOST")?
                || check_condition(&condition, "CONTROLLER_DRAW_COUNT_AT_LEAST")?)
        {
            return Err(error(
                "Ability-local reduction requires a closed public hand or draw threshold",
            ));
        }
    } else if direction.eq("increase")? {
        let hand = call(
            py,
            QUERY,
            "ObjectQuerySpec",
            (),
            Some(&fields!(py, "zones" => ("hand",))),
        )?;
        let kind = attr(py, CHAR, "CharacteristicQuantityScope")?.getattr("CONTROLLER_ZONE")?;
        let expected = call(
            py,
            CHAR,
            "CharacteristicQuantitySpec",
            (),
            Some(&fields!(py, "scope" => kind, "query" => hand)),
        )?;
        if !condition.is_none() || !quantity.eq(expected)? || any_colors(&mana)? {
            return Err(error(
                "Ability-local increase requires only generic mana per unqualified own hand card",
            ));
        }
    } else {
        return Err(error("Ability-local adjustment direction is unsupported"));
    }
    set_field(value, "mana", &mana)
}

fn read_modifier<'py>(owner: &Value<'py>, val: &Value<'py>, family: &str) -> PyResult<Value<'py>> {
    let py = owner.py();
    let version = get(val, "schema_version")?;
    let (keys, expected, failure): (&[&str], i64, &str) = match family {
        "conditional" => (
            &["schema_version", "generic", "condition"],
            1,
            "Conditional activation reduction fields are incomplete or unknown",
        ),
        "opponent" => (
            &[
                "schema_version",
                "generic",
                "minimum",
                "opponent_controlled_query",
            ],
            4,
            "Opponent activation reduction requires its complete version-four fields",
        ),
        _ => (
            &[
                "schema_version",
                "mana",
                "direction",
                "condition",
                "quantity",
            ],
            2,
            "Ability-local public adjustment fields are incomplete or unknown",
        ),
    };
    if !exact_fields(val, keys)?
        || !exact_int(&version, expected)?
        || (family == "opponent" && !map(val)?)
    {
        return Err(error(failure));
    }
    if family == "conditional" {
        let condition = attr(py, STATE, "FixedPublicStateConditionSpec")?
            .call_method1("from_dict", (get(val, "condition")?,))?;
        return owner.call1((get(val, "generic")?, condition));
    }
    if family == "opponent" {
        let query = attr(py, QUERY, "ObjectQuerySpec")?
            .call_method1("from_dict", (get(val, "opponent_controlled_query")?,))?;
        return owner.call1((get(val, "generic")?, get(val, "minimum")?, query));
    }
    let parse = |field: &str, module: &str, class: &str| -> PyResult<Value<'py>> {
        let raw = get(val, field)?;
        if raw.is_none() {
            Ok(raw)
        } else {
            attr(py, module, class)?.call_method1("from_dict", (raw,))
        }
    };
    owner.call1((
        freeze(&get(val, "mana")?)?,
        get(val, "direction")?,
        parse("condition", STATE, "FixedPublicStateConditionSpec")?,
        parse("quantity", CHAR, "CharacteristicQuantitySpec")?,
    ))
}

fn serialized_modifier<'py>(value: &Value<'py>, family: &str) -> PyResult<Value<'py>> {
    let py = value.py();
    let wire = match family {
        "conditional" => fields!(py, "schema_version" => 1, "generic" => value.getattr("generic")?,
            "condition" => value.getattr("condition")?.call_method0("to_dict")?),
        "opponent" => {
            fields!(py, "schema_version" => 4, "generic" => value.getattr("generic")?, "minimum" => value.getattr("minimum")?,
            "opponent_controlled_query" => value.getattr("opponent_controlled_query")?.call_method0("to_dict")?)
        }
        "rad" => {
            fields!(py, "schema_version" => 5, "per_player_counter" => attr(py, "quorune.rad_counter_model", "RAD_COUNTER")?)
        }
        _ => {
            let serialized = |field| -> PyResult<Value<'py>> {
                let object = value.getattr(field)?;
                if object.is_none() {
                    Ok(object)
                } else {
                    object.call_method0("to_dict")
                }
            };
            fields!(py, "schema_version" => 2, "mana" => dict_copy(&value.getattr("mana")?)?, "direction" => value.getattr("direction")?,
                    "condition" => serialized("condition")?, "quantity" => serialized("quantity")?)
        }
    };
    Ok(wire.into_any())
}

fn distinct_land_names(quantity: &Value<'_>) -> PyResult<bool> {
    Ok(quantity.getattr("schema_version")?.eq(2)?
        && enum_is(
            &quantity.getattr("reduction")?,
            CHAR,
            "CharacteristicQuantityReduction",
            "DISTINCT_PUBLIC_NAMES",
        )?
        && quantity.getattr("query")?.eq(attr(
            quantity.py(),
            CHAR,
            "DISTINCT_LAND_NAMES_QUERY",
        )?)?)
}

fn local_authority(quantity: &Value<'_>) -> PyResult<()> {
    for class in [
        "ConditionalActivationReduction",
        "AbilityLocalPublicManaAdjustment",
        "TargetActivationReduction",
        "OpponentControlledActivationReduction",
        "AbilityLocalRadReduction",
    ] {
        if model_is(quantity, class)? {
            return Ok(());
        }
    }
    if model_is(quantity, "PublicCharacteristicAggregateSpec")? {
        if !quantity.getattr("schema_version")?.eq(1)?
            || !quantity
                .getattr("controller_relation")?
                .eq("source_controller")?
        {
            return Err(error(
                "Ability-local aggregate requires current controlled battlefield objects",
            ));
        }
        return Ok(());
    }
    if !obj_is(quantity, CHAR, "CharacteristicQuantitySpec")?
        || !quantity.getattr("multiplier")?.eq(1)?
        || truth(&quantity.getattr("offset")?)?
        || truth(&quantity.getattr("exclude_attached_object")?)?
    {
        return Err(error(
            "Ability-local mana reduction requires an unscaled public quantity",
        ));
    }
    let version = quantity.getattr("schema_version")?;
    if scope(quantity, "SOURCE_COUNTER")? && version.eq(1)? {
        return Ok(());
    }
    let filter = quantity.getattr("query")?;
    if scope(quantity, "CONTROLLER_ZONE")? && !filter.is_none() {
        let zones = filter.getattr("zones")?;
        if version.eq(1)? && (zones.eq(("battlefield",))? || zones.eq(("graveyard",))?) {
            return Ok(());
        }
        if version.eq(2)?
            && !truth(&quantity.getattr("exclude_source")?)?
            && (enum_is(
                &quantity.getattr("reduction")?,
                CHAR,
                "CharacteristicQuantityReduction",
                "DISTINCT_BASIC_LAND_TYPES",
            )? || distinct_land_names(quantity)?)
        {
            return Ok(());
        }
    }
    Err(error(
        "Ability-local reduction requires a represented controlled or source count",
    ))
}

fn read_local<'py>(value: &Value<'py>) -> PyResult<Value<'py>> {
    let py = value.py();
    if !map(value)? {
        return Err(error("Ability-local mana reduction must be a descriptor"));
    }
    let model = if value.contains("per_player_counter")? || get(value, "schema_version")?.eq(5)? {
        "AbilityLocalRadReduction"
    } else if value.contains("opponent_controlled_query")? {
        "OpponentControlledActivationReduction"
    } else if value.contains("target_metric")? {
        "TargetActivationReduction"
    } else if value.contains("direction")? || value.contains("mana")? {
        "AbilityLocalPublicManaAdjustment"
    } else if value.contains("condition")? || value.contains("generic")? {
        "ConditionalActivationReduction"
    } else if value.contains("characteristic")? {
        "PublicCharacteristicAggregateSpec"
    } else {
        "CharacteristicQuantitySpec"
    };
    let reduction = attr(py, MODEL, model)?.call_method1("from_dict", (value,))?;
    local_authority(&reduction)?;
    Ok(reduction)
}

fn fixed_validate(value: &Value<'_>) -> PyResult<()> {
    let py = value.py();
    let version = value.getattr("schema_version")?;
    if !integer(&version) || !version.ge(1)? || !version.le(3)? {
        return Err(error("Unsupported activation-cost modifier schema"));
    }
    let provider = value.getattr("source_is_provider")?;
    if !boolean(&provider) {
        return Err(error(
            "Activation modifier source identity flag must be boolean",
        ));
    }
    let multiplier = value.getattr("multiplier")?;
    let target = value.getattr("target_condition")?;
    let amount = value.getattr("generic_adjustment")?;
    if !version.eq(3)? && !multiplier.is_none() {
        return Err(error(
            "Historical activation modifiers reserve public multipliers",
        ));
    }
    if version.eq(3)? {
        if !map(&multiplier)? || !target.is_none() || truth(&provider)? {
            return Err(error(
                "Public quantity activation modifiers require only a multiplier",
            ));
        }
        if amount.ge(0)? {
            return Err(error(
                "Public quantity activation modifiers reduce generic mana",
            ));
        }
        set_field(value, "multiplier", &freeze(&multiplier)?)?;
    } else if version.eq(1)? {
        if !target.is_none() || truth(&provider)? {
            return Err(error(
                "Historical activation modifiers reserve target conditions",
            ));
        }
    } else if !model_is(&target, "TargetCostSubjectSpec")? {
        return Err(error(
            "Target-dependent activation modifier requires its typed subject",
        ));
    }
    if !integer(&amount) || amount.eq(0)? {
        return Err(error(
            "Activation-cost adjustments must be nonzero integers",
        ));
    }
    let min = value.getattr("minimum_mana")?;
    if !integer(&min) || (!min.eq(0)? && !min.eq(1)?) {
        return Err(error(
            "Activation-cost reductions support per-effect minima zero or one",
        ));
    }
    if amount.gt(0)? && truth(&min)? {
        return Err(error("Cost increases do not impose a reduction minimum"));
    }
    let subject = value.getattr("subject_relation")?;
    let controller = value.getattr("controller_relation")?;
    let kind = value.getattr("ability_scope")?;
    let equipment = subject.eq(attr(py, MODEL, "OTHER_EQUIPMENT_ACTIVATION_SUBJECT")?)?;
    if !equipment && !one_of(&subject, &["query", "any", "enchanted_object"])? {
        return Err(error("Unsupported activation-cost source relation"));
    }
    if !one_of(
        &controller,
        &["any", "source_controller", "source_opponents"],
    )? {
        return Err(error("Unsupported activation-cost controller relation"));
    }
    if !one_of(
        &kind,
        &[
            "all", "nonmana", "equip", "cycling", "ninjutsu", "boast", ROOM_SCOPE,
        ],
    )? || (kind.eq("boast")? && !version.eq(3)?)
    {
        return Err(error("Unsupported activation-cost ability scope"));
    }
    let predicate = value.getattr("predicate")?;
    if !obj_is(&predicate, QUERY, "ObjectQuerySpec")? {
        return Err(error("Activation-cost source predicates must be typed"));
    }
    for (scope, message) in [
        (
            "ninjutsu",
            "Ninjutsu applies only to the controller’s fixed generic reduction",
        ),
        (
            ROOM_SCOPE,
            "Room unlock applies only to the controller's fixed generic reduction",
        ),
    ] {
        if kind.eq(scope)?
            && (!version.eq(1)?
                || !subject.eq("any")?
                || !controller.eq("source_controller")?
                || amount.ge(0)?
                || truth(&min)?)
        {
            return Err(error(message));
        }
    }
    if equipment
        && (!version.eq(1)?
            || !controller.eq("source_controller")?
            || !kind.eq("equip")?
            || amount.ge(0)?
            || !min.eq(0)?
            || !predicate.eq(attr(py, MODEL, "OTHER_EQUIPMENT_ACTIVATION_PREDICATE")?)?)
    {
        return Err(error(
            "Other Equipment applies only to an exact generic equip reduction",
        ));
    }
    if subject.eq("any")? {
        if !predicate.eq(call(py, QUERY, "ObjectQuerySpec", (), None)?)? {
            return Err(error(
                "All-zone activation modifiers reserve their object predicate",
            ));
        }
        return Ok(());
    }
    let kwargs = fields!(py, "zones" => ("battlefield",));
    for field in [
        "types_all",
        "types_any",
        "excluded_types",
        "subtypes_all",
        "subtypes_any",
        "colors_all",
        "colors_any",
        "colorless",
        "token",
    ] {
        kwargs.set_item(field, predicate.getattr(field)?)?;
    }
    if !predicate.eq(call(py, QUERY, "ObjectQuerySpec", (), Some(&kwargs))?)? {
        return Err(error(
            "Activation modifiers require a closed public battlefield predicate",
        ));
    }
    Ok(())
}

fn fixed_to_dict<'py>(value: &Value<'py>) -> PyResult<Value<'py>> {
    let py = value.py();
    let version = value.getattr("schema_version")?;
    let result = fields!(py, "schema_version" => &version, "generic_adjustment" => value.getattr("generic_adjustment")?,
        "minimum_mana" => value.getattr("minimum_mana")?, "subject_relation" => value.getattr("subject_relation")?,
        "controller_relation" => value.getattr("controller_relation")?, "ability_scope" => value.getattr("ability_scope")?,
        "predicate" => value.getattr("predicate")?.call_method0("to_dict")?);
    if version.eq(2)? {
        result.set_item(
            "target_condition",
            value.getattr("target_condition")?.call_method0("to_dict")?,
        )?;
        result.set_item("source_is_provider", value.getattr("source_is_provider")?)?;
    }
    if version.eq(3)? {
        result.set_item(
            "multiplier",
            call(
                py,
                IMMUTABLE,
                "thaw_value",
                (value.getattr("multiplier")?,),
                None,
            )?,
        )?;
    }
    Ok(result.into_any())
}

fn fixed_from_dict<'py>(class: &Value<'py>, value: &Value<'py>) -> PyResult<Value<'py>> {
    let py = value.py();
    if !map(value)? {
        return Err(error("Activation-cost modifier fields are closed"));
    }
    let mut expected = vec![
        "schema_version",
        "generic_adjustment",
        "minimum_mana",
        "subject_relation",
        "controller_relation",
        "ability_scope",
        "predicate",
    ];
    let version = get(value, "schema_version")?;
    let targeted = version.eq(2)?;
    if targeted {
        expected.extend(["target_condition", "source_is_provider"]);
    }
    if version.eq(3)? {
        expected.push("multiplier");
    }
    if !exact_fields(value, &expected)? {
        return Err(error("Activation-cost modifier fields are closed"));
    }
    let kwargs = dict_copy(value)?;
    let query = attr(py, QUERY, "ObjectQuerySpec")?
        .call_method1("from_dict", (get(value, "predicate")?,))?;
    kwargs.set_item("predicate", query)?;
    if targeted {
        let condition = attr(py, "quorune.target_cost_subject", "TargetCostSubjectSpec")?
            .call_method1("from_dict", (get(value, "target_condition")?,))?;
        kwargs.set_item("target_condition", condition)?;
    }
    class.call((), Some(&kwargs))
}

fn op<'py>(
    py: Python<'py>,
    name: &str,
    first: &Value<'py>,
    second: &Value<'py>,
) -> PyResult<Value<'py>> {
    call(py, "operator", name, (first, second), None)
}

fn choose_limit<'py>(first: Value<'py>, second: Value<'py>, maximum: bool) -> PyResult<Value<'py>> {
    let comparison = first.gt(&second)?;
    Ok(if comparison == maximum { first } else { second })
}

fn mana_vector<'py>(
    ability: &Value<'py>,
    legendary: &Value<'py>,
    announced: &Value<'py>,
) -> PyResult<Value<'py>> {
    let py = ability.py();
    let mana = ability.getattr("mana")?;
    let data = PyDict::new(py);
    let number = |name| -> PyResult<Value<'py>> {
        let raw = mana.call_method1("get", (name, 0))?;
        call(py, "builtins", "int", (raw,), None)
    };
    let mut generic = number("GENERIC")?;
    if !integer(announced) || announced.lt(0)? {
        return Err(error(
            "Announced activation X must be a nonnegative integer",
        ));
    }
    let declared = ability.getattr("announced_x_symbols")?;
    if !declared.is_none() {
        generic = op(py, "add", &generic, &op(py, "mul", &declared, announced)?)?;
    }
    for color in ["W", "U", "B", "R", "G", "C"] {
        data.set_item(color, number(color)?)?;
    }
    let mentioned = ability.getattr("generic_reduction_per_legendary_creature")?;
    if truth(&mentioned)? {
        let zero = 0i32.into_pyobject(py)?.into_any();
        let count = choose_limit(zero.clone(), legendary.clone(), true)?;
        let reduction = op(py, "mul", &mentioned, &count)?;
        generic = choose_limit(zero, op(py, "sub", &generic, &reduction)?, true)?;
    }
    let ordered = fields!(py, "GENERIC" => generic);
    ordered.call_method1("update", (data,))?;
    Ok(ordered.into_any())
}

fn local_dependencies<'py>(reduction: &Value<'py>, zone: &Value<'py>) -> PyResult<Value<'py>> {
    let py = reduction.py();
    let basic = attr(py, MODEL, "ABILITY_LOCAL_PUBLIC_VALUE_CAPABILITY")?;
    if model_is(reduction, "TargetActivationReduction")? {
        return tuple(
            py,
            &[attr(py, MODEL, "TARGET_ACTIVATION_VALUE_CAPABILITY")?],
        );
    }
    if model_is(reduction, "AbilityLocalRadReduction")? {
        return tuple(
            py,
            &[
                basic,
                attr(py, "quorune.rad_counter_model", "RAD_CAPABILITY")?,
            ],
        );
    }
    if obj_is(reduction, CHAR, "CharacteristicQuantitySpec")? && zone.eq("battlefield")? {
        let local = attr(py, MODEL, "ABILITY_LOCAL_MANA_REDUCTION_CAPABILITY")?;
        if distinct_land_names(reduction)? {
            return tuple(
                py,
                &[local, attr(py, CHAR, "DISTINCT_PUBLIC_NAMES_CAPABILITY")?],
            );
        }
        return tuple(py, &[local]);
    }
    let mut caps = vec![basic];
    let raw = reduction.call_method0("to_dict")?;
    caps.extend(values(&call(
        py,
        QUERY,
        "object_query_capabilities",
        (&raw,),
        None,
    )?)?);
    if model_is(reduction, "OpponentControlledActivationReduction")? {
        caps.push(attr(
            py,
            MODEL,
            "OPPONENT_CONTROLLED_ACTIVATION_CAPABILITY",
        )?);
    } else {
        caps.extend(values(&call(
            py,
            CHAR,
            "characteristic_quantity_capabilities",
            (&raw,),
            None,
        )?)?);
        if model_is(reduction, "PublicCharacteristicAggregateSpec")? {
            caps.extend(values(&reduction.getattr("capability_dependencies")?)?);
        }
    }
    let unique = PySet::new(py, caps)?;
    Ok(PyTuple::new(
        py,
        values(&call(py, "builtins", "sorted", (unique,), None)?)?,
    )?
    .into_any())
}

fn reduction_validate(value: &Value<'_>) -> PyResult<()> {
    let mana = reduce_empty(&value.getattr("mana")?)?;
    let floor = value.getattr("minimum_mana")?;
    if !integer(&floor) || (!floor.eq(0)? && !floor.eq(1)?) {
        return Err(error("Mana reduction minimum must be zero or one"));
    }
    if truth(&floor)? && any_colors(&mana)? {
        return Err(error(
            "Minimum-one reductions must reduce only generic mana",
        ));
    }
    set_field(value, "mana", &mana)
}

fn source_validate(value: &Value<'_>) -> PyResult<()> {
    let py = value.py();
    let id = value.getattr("component_id")?;
    let spec = value.getattr("spec")?;
    if !text(&id) || id.len()? == 0 || !model_is(&spec, "FixedActivationCostModifierSpec")? {
        return Err(error(
            "Activation cost source requires typed component identity",
        ));
    }
    let refs = value.getattr("eligible_refs")?;
    if !refs.is_none() {
        if !refs.is_instance_of::<PyTuple>() {
            return Err(error(
                "Activation cost source requires distinct current target references",
            ));
        }
        for entry in refs.try_iter()? {
            let entry = entry?;
            if !text(&entry) || entry.len()? == 0 {
                return Err(error(
                    "Activation cost source requires distinct current target references",
                ));
            }
        }
        if PySet::new(py, values(&refs)?)?.len() != refs.len()? {
            return Err(error(
                "Activation cost source requires distinct current target references",
            ));
        }
    }
    if spec.getattr("schema_version")?.eq(1)? != refs.is_none() {
        return Err(error(
            "Activation target references must match the modifier version",
        ));
    }
    Ok(())
}

fn reduce_price<'py>(
    requirements: Value<'py>,
    reduction: &Value<'py>,
    snow: &Value<'py>,
    stock: bool,
) -> PyResult<Value<'py>> {
    let py = requirements.py();
    let before = requirements.get_item("GENERIC")?;
    let mut values = Vec::new();
    for key in attr(py, POWER, "MANA_KEYS")?.try_iter()?.skip(1) {
        values.push(requirements.get_item(key?)?);
    }
    let other = op(
        py,
        "add",
        snow,
        &call(py, "builtins", "sum", (tuple(py, &values)?,), None)?,
    )?;
    let gain = reduction.getattr("mana")?;
    let result = if stock {
        call(
            py,
            POWER,
            "apply_ordinary_mana_reduction",
            (&requirements, gain),
            None,
        )?;
        requirements
    } else {
        dict_copy(&reduce_mana(&requirements, &gain)?)?.into_any()
    };
    let zero = 0i32.into_pyobject(py)?.into_any();
    let floor = choose_limit(
        zero,
        op(py, "sub", &reduction.getattr("minimum_mana")?, &other)?,
        true,
    )?;
    let floor = choose_limit(before, floor, false)?;
    let amount = choose_limit(result.get_item("GENERIC")?, floor, true)?;
    result.set_item("GENERIC", amount)?;
    if stock { Ok(result) } else { freeze(&result) }
}

fn price_model<'py>(label: &Value<'py>, data: &Value<'py>) -> PyResult<Value<'py>> {
    call(
        label.py(),
        MODEL,
        "ActivationCostPrice",
        (label, data),
        None,
    )
}

fn prices<'py>(
    requirements: &Value<'py>,
    modifiers: &Value<'py>,
    reductions: &Value<'py>,
    snow: &Value<'py>,
) -> PyResult<Value<'py>> {
    let py = requirements.py();
    if !integer(snow) || snow.lt(0)? {
        return Err(error("Snow payment must be a nonnegative integer"));
    }
    let native = attr(py, MODEL, "_NATIVE_PRICES")?;
    if !native.is_none()
        && truth(&call(
            py,
            MODEL,
            "_stock_price_steps",
            (modifiers, reductions),
            None,
        )?)?
    {
        let quoted = call(py, POWER, "stock_mana_fields", (requirements,), None)?;
        if !quoted.is_none() {
            let result = native.call1((
                quoted,
                modifiers,
                reductions,
                snow,
                attr(py, IMMUTABLE, "FrozenMap")?,
                attr(py, MODEL, "ActivationManaReduction")?,
                attr(py, MODEL, "FixedActivationCostModifierSpec")?,
            ))?;
            if !result.is_none() {
                let mut prices = Vec::new();
                for price in result.try_iter()? {
                    let price = price?;
                    prices.push(price_model(
                        &price.get_item(0)?,
                        &freeze(&price.get_item(1)?)?,
                    )?);
                }
                return tuple(py, &prices);
            }
        }
    }
    let specs = values(modifiers)?;
    let own_reductions = values(reductions)?;
    for spec in &specs {
        if !model_is(spec, "FixedActivationCostModifierSpec")? {
            return Err(error("Activation-cost modifiers must be typed"));
        }
    }
    for reduction in &own_reductions {
        if !model_is(reduction, "ActivationManaReduction")? {
            return Err(error("Activation mana reductions must be typed"));
        }
    }
    let mut base = reduce_empty(requirements)?;
    let zero = 0i32.into_pyobject(py)?.into_any();
    let taxes = specs
        .iter()
        .map(|spec| choose_limit(zero.clone(), spec.getattr("generic_adjustment")?, true))
        .collect::<PyResult<Vec<_>>>()?;
    let tax = call(py, "builtins", "sum", (tuple(py, &taxes)?,), None)?;
    if truth(&tax)? || !integer(&tax) {
        let taxed = dict_copy(&base)?;
        taxed.set_item("GENERIC", op(py, "add", &base.get_item("GENERIC")?, &tax)?)?;
        base = freeze(taxed.as_any())?;
    }
    let mut reducers = own_reductions;
    for spec in specs {
        let adjustment = spec.getattr("generic_adjustment")?;
        if !adjustment.lt(0)? {
            continue;
        }
        let mana = fields!(py, "GENERIC" => adjustment.call_method0("__neg__")?);
        reducers.push(call(
            py,
            MODEL,
            "ActivationManaReduction",
            (freeze(mana.as_any())?, spec.getattr("minimum_mana")?),
            None,
        )?);
    }
    if reducers.is_empty() {
        return tuple(py, &[price_model(&string(py, "minimum_first"), &base)?]);
    }
    let mut minimums = Vec::new();
    let mut unrestricted = Vec::new();
    let mut stock = (requirements.get_type().is(&py.get_type::<PyDict>())
        || requirements
            .get_type()
            .as_any()
            .is(attr(py, IMMUTABLE, "FrozenMap")?))
        && integer(&tax);
    let model = attr(py, MODEL, "ActivationManaReduction")?;
    for value in reducers {
        stock &= value.get_type().as_any().is(&model);
        if truth(&value.getattr("minimum_mana")?)? {
            minimums.push(value);
        } else {
            unrestricted.push(value);
        }
    }
    let mut result = Vec::new();
    let mut first: Option<Value<'py>> = None;
    for (name, groups) in [
        ("minimum_first", [&minimums, &unrestricted]),
        ("unrestricted_first", [&unrestricted, &minimums]),
    ] {
        if name == "unrestricted_first" && stock && (minimums.is_empty() || unrestricted.is_empty())
        {
            break;
        }
        let mut quote = if stock {
            dict_copy(&base)?.into_any()
        } else {
            base.clone()
        };
        for group in groups {
            for step in group {
                quote = reduce_price(quote, step, snow, stock)?;
            }
        }
        if stock {
            quote = freeze(&quote)?;
        }
        if let Some(initial) = &first {
            if quote.eq(initial)? {
                continue;
            }
        } else {
            first = Some(quote.clone());
        }
        result.push(price_model(&string(py, name), &quote)?);
    }
    tuple(py, &result)
}

#[pyclass]
pub(crate) struct ActivationPriceModels;

#[pymethods]
impl ActivationPriceModels {
    #[staticmethod]
    fn validate_modifier(value: &Value<'_>, family: &str) -> PyResult<()> {
        match family {
            "conditional" => validate_conditional(value),
            "opponent" => validate_opposing(value),
            "public" => validate_public_adjustment(value),
            "fixed" => fixed_validate(value),
            "source" => source_validate(value),
            "reduction" => reduction_validate(value),
            _ => Err(error("Unsupported activation price model")),
        }
    }
    #[staticmethod]
    fn serialize_modifier<'py>(value: &Value<'py>, family: &str) -> PyResult<Value<'py>> {
        if family == "fixed" {
            fixed_to_dict(value)
        } else {
            serialized_modifier(value, family)
        }
    }
    #[staticmethod]
    fn read_modifier<'py>(
        class: &Value<'py>,
        value: &Value<'py>,
        family: &str,
    ) -> PyResult<Value<'py>> {
        if family == "fixed" {
            return fixed_from_dict(class, value);
        }
        if family == "rad" {
            let model = class.call0()?;
            if !map(value)?
                || !value.eq(serialized_modifier(&model, "rad")?)?
                || !integer(&get(value, "schema_version")?)
            {
                return Err(error(
                    "Ability-local rad reduction requires its exact public player counter",
                ));
            }
            return Ok(model);
        }
        read_modifier(class, value, family)
    }
    #[staticmethod]
    fn validate_local(value: &Value<'_>) -> PyResult<()> {
        local_authority(value)
    }
    #[staticmethod]
    fn read_local<'py>(value: &Value<'py>) -> PyResult<Value<'py>> {
        read_local(value)
    }
    #[staticmethod]
    fn supports_origin(
        zones: &Value<'_>,
        discard: &Value<'_>,
        reduction: &Value<'_>,
    ) -> PyResult<bool> {
        let py = zones.py();
        if model_is(reduction, "OpponentControlledActivationReduction")? {
            return Ok(zones.eq(("graveyard",))? && discard.is(&PyBool::new(py, false)));
        }
        Ok(zones.eq(("battlefield",))?
            || (zones.eq(("hand",))?
                && discard.is(&PyBool::new(py, true))
                && controlled_count(reduction)?
                && !truth(&reduction.getattr("exclude_source")?)?))
    }
    #[staticmethod]
    fn local_dependencies<'py>(reduction: &Value<'py>, zone: &Value<'py>) -> PyResult<Value<'py>> {
        local_dependencies(reduction, zone)
    }
    #[staticmethod]
    fn base_mana<'py>(
        value: &Value<'py>,
        legends: &Value<'py>,
        x: &Value<'py>,
    ) -> PyResult<Value<'py>> {
        mana_vector(value, legends, x)
    }
    #[staticmethod]
    fn applies_to_targets(value: &Value<'_>, targets: &Value<'_>) -> PyResult<bool> {
        let refs = value.getattr("eligible_refs")?;
        if refs.is_none() {
            return Ok(true);
        }
        for target in targets.try_iter()? {
            if refs.contains(target?)? {
                return Ok(true);
            }
        }
        Ok(false)
    }
    #[staticmethod]
    fn calculate_prices<'py>(
        requirements: &Value<'py>,
        modifiers: &Value<'py>,
        reductions: &Value<'py>,
        snow: &Value<'py>,
    ) -> PyResult<Value<'py>> {
        prices(requirements, modifiers, reductions, snow)
    }
}
