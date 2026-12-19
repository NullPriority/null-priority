//! Fixed cost model validation and encoding behind the existing Python dataclass.

use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use pyo3::types::{PyDict, PyInt, PyList, PyString, PyTuple};

use crate::python_scalar_bridge::{
    Value, attr, call, dict_copy, exact_fields, exact_int, fields, get, map, sequence, string,
    truth, tuple, values,
};

const OWNER: &str = "quorune.fixed_effect_payment";
const MODEL: &str = "quorune.object_predicate";
const IMMUTABLE: &str = "quorune.replacement.immutable";
const HYBRID: &str = "quorune.rules.hybrid_resolution_payment";
const BLIGHT: &str = "quorune.rules.blight_model";
const RETURN: &str = "return_owner_hand";
const COLORS: &[&str] = &["GENERIC", "W", "U", "B", "R", "G", "C"];
const BATTLEFIELD_TYPES: &[&str] = &[
    "artifact",
    "battle",
    "creature",
    "enchantment",
    "land",
    "planeswalker",
];

pub(super) fn invalid(msg: &str) -> PyErr {
    PyValueError::new_err(msg.to_owned())
}
pub(super) fn none(py: Python<'_>) -> Value<'_> {
    py.None().into_bound(py)
}
pub(super) fn integer(value: &Value<'_>) -> bool {
    value.get_type().is(&value.py().get_type::<PyInt>())
}
pub(super) fn is_string(value: &Value<'_>) -> bool {
    value.get_type().is(&value.py().get_type::<PyString>())
}
pub(super) fn text(value: &Value<'_>) -> PyResult<bool> {
    Ok(is_string(value) && truth(value)?)
}
pub(super) fn empty_tuple(value: &Value<'_>) -> PyResult<bool> {
    Ok(value.eq(tuple(value.py(), &[])?)?)
}
pub(super) fn frozen<'py>(value: &Value<'py>) -> PyResult<Value<'py>> {
    call(value.py(), IMMUTABLE, "FrozenMap", (value,), None)
}
pub(super) fn thaw<'py>(value: &Value<'py>) -> PyResult<Value<'py>> {
    call(value.py(), IMMUTABLE, "thaw_value", (value,), None)
}
pub(super) fn rule<'py>(py: Python<'py>, name: &str) -> PyResult<Value<'py>> {
    attr(py, OWNER, name)
}
pub(super) fn spec<'py>(
    py: Python<'py>,
    kind: &str,
    args: &Bound<'py, PyDict>,
) -> PyResult<Value<'py>> {
    call(py, OWNER, "FixedEffectPaymentSpec", (kind,), Some(args))
}
pub(super) fn decode<'py>(raw: &Value<'py>, allow: bool) -> PyResult<Value<'py>> {
    rule(raw.py(), "FixedEffectPaymentSpec")?.call_method(
        "from_dict",
        (raw,),
        Some(&fields!(raw.py(), "allow_mandatory" => allow)),
    )
}

fn choice_query<'py>(py: Python<'py>, args: &Bound<'py, PyDict>) -> PyResult<Value<'py>> {
    call(py, MODEL, "ObjectQuerySpec", (), Some(args))
}

fn maybe_query(value: &Value<'_>) -> PyResult<bool> {
    value.is_instance(&attr(value.py(), MODEL, "ObjectQuerySpec")?)
}

fn set_slot(value: &Value<'_>, field: &str, bound: &Value<'_>) -> PyResult<()> {
    attr(value.py(), "builtins", "object")?.call_method1("__setattr__", (value, field, bound))?;
    Ok(())
}

fn subset(rows: &Value<'_>, allowed: &[&str]) -> PyResult<bool> {
    for row in rows.try_iter()? {
        let row = row?;
        let mut found = false;
        for allowed in allowed {
            if row.eq(*allowed)? {
                found = true;
                break;
            }
        }
        if !found {
            return Ok(false);
        }
    }
    Ok(true)
}

fn creature_subtype(word: &Value<'_>) -> PyResult<bool> {
    Ok(call(
        word.py(),
        "quorune.creature_subtypes",
        "canonical_creature_subtype",
        (word,),
        None,
    )?
    .eq(word)?)
}

fn validate_tap(predicate: &Value<'_>) -> PyResult<()> {
    let py = predicate.py();
    if !maybe_query(predicate)? {
        return Err(invalid(
            "Tap payments require a closed current-object predicate",
        ));
    }
    let controller = predicate.getattr("controller")?;
    let types = predicate.getattr("types_all")?;
    let subtypes = predicate.getattr("subtypes_all")?;
    let excluded = predicate.getattr("excluded_subtypes")?;
    let args = fields!(py, "zones" => ("battlefield",), "controller" => &controller, "tapped" => false,
        "known_to_actor" => true, "exclude_ref" => predicate.getattr("exclude_ref")?,
        "types_all" => &types, "subtypes_all" => &subtypes, "excluded_subtypes" => &excluded);
    let invalid =
        || invalid("Tap payment predicate is outside the closed controlled untapped family");
    if !predicate.eq(choice_query(py, &args)?)?
        || !text(&controller)?
        || !subset(&types, BATTLEFIELD_TYPES)?
        || !(truth(&types)? || truth(&subtypes)?)
        || !(empty_tuple(&excluded)? || excluded.eq(("human",))?)
        || (truth(&excluded)? && !types.eq(("creature",))?)
    {
        return Err(invalid());
    }
    for subtype in subtypes.try_iter()? {
        let subtype = subtype?;
        if !creature_subtype(&subtype)?
            && !subset(
                &tuple(py, &[subtype])?,
                &[
                    "food", "gate", "forest", "island", "mountain", "plains", "swamp",
                ],
            )?
        {
            return Err(invalid());
        }
    }
    Ok(())
}

fn basic_vector(vector: &Value<'_>) -> PyResult<bool> {
    if !map(vector)? || !exact_fields(vector, COLORS)? {
        return Ok(false);
    }
    for color in COLORS {
        let amount = vector.get_item(*color)?;
        if !integer(&amount) || amount.lt(0)? {
            return Ok(false);
        }
    }
    Ok(true)
}

fn no_fields(value: &Value<'_>, fields: &[&str]) -> PyResult<bool> {
    for field in fields {
        if !value.getattr(*field)?.is_none() {
            return Ok(false);
        }
    }
    Ok(true)
}

fn calculated(value: &Value<'_>, death: bool) -> PyResult<()> {
    let kind = value.getattr("kind")?;
    let amount = value.getattr("amount")?;
    if death {
        if !kind.eq("life")?
            || !integer(&amount)
            || amount.lt(0)?
            || !no_fields(
                value,
                &["requirements", "predicate", "counter_name", "source_ref"],
            )?
            || !empty_tuple(&value.getattr("hybrid_symbols")?)?
        {
            return Err(invalid(
                "An equipped death quotes exactly one nonnegative life price",
            ));
        }
        return Ok(());
    }
    let requirements = value.getattr("requirements")?;
    let valid =
        || invalid("An opponent's source-power payment quotes one nonnegative generic mana price");
    if !kind.eq("mana")?
        || !exact_int(&amount, 1)?
        || !basic_vector(&requirements)?
        || !no_fields(value, &["predicate", "counter_name", "source_ref"])?
        || !empty_tuple(&value.getattr("hybrid_symbols")?)?
    {
        return Err(valid());
    }
    for color in &COLORS[1..] {
        if truth(&requirements.get_item(*color)?)? {
            return Err(valid());
        }
    }
    set_slot(value, "requirements", &frozen(&requirements)?)
}

fn controlled_predicate<'py>(controller: &Value<'py>, kind: &Value<'py>) -> PyResult<Value<'py>> {
    let py = controller.py();
    choice_query(
        py,
        &fields!(py,
        "zones" => ("battlefield",), "controller" => controller, "types_any" => (kind,), "known_to_actor" => true),
    )
}

fn mandatory_discard(value: &Value<'_>) -> PyResult<()> {
    let predicate = value.getattr("predicate")?;
    let valid = || invalid("Mandatory discard payment requires one unqualified owned hand card");
    if !value.getattr("kind")?.eq("discard")?
        || !exact_int(&value.getattr("amount")?, 1)?
        || !no_fields(value, &["requirements", "counter_name", "source_ref"])?
        || !maybe_query(&predicate)?
    {
        return Err(valid());
    }
    let owner = predicate.getattr("owner")?;
    if !text(&owner)?
        || !predicate.eq(choice_query(
            value.py(),
            &fields!(value.py(),
        "zones" => ("hand",), "owner" => owner, "known_to_actor" => true),
        )?)?
    {
        return Err(valid());
    }
    Ok(())
}

fn mandatory_sacrifice(value: &Value<'_>, kind: &Value<'_>) -> PyResult<()> {
    let predicate = value.getattr("predicate")?;
    let valid = || {
        invalid(&format!(
            "Mandatory {} sacrifice requires one controlled {}",
            kind.str()
                .map(|s| s.to_string_lossy().into_owned())
                .unwrap_or_default(),
            kind.str()
                .map(|s| s.to_string_lossy().into_owned())
                .unwrap_or_default()
        ))
    };
    if !value.getattr("kind")?.eq("sacrifice")?
        || !exact_int(&value.getattr("amount")?, 1)?
        || !no_fields(value, &["requirements", "counter_name", "source_ref"])?
        || !maybe_query(&predicate)?
    {
        return Err(valid());
    }
    let controller = predicate.getattr("controller")?;
    if exact_int(&value.getattr("schema_version")?, 22)? {
        let py = value.py();
        let args = fields!(py, "zones" => ("battlefield",), "controller" => &controller,
            "types_all" => ("creature",), "excluded_subtypes" => ("demon",));
        if !text(&controller)? || !predicate.eq(choice_query(py, &args)?)? {
            return Err(valid());
        }
        return Ok(());
    }
    if !text(&controller)? || !predicate.eq(controlled_predicate(&controller, kind)?)? {
        return Err(valid());
    }
    Ok(())
}

fn blight(value: &Value<'_>) -> PyResult<()> {
    let py = value.py();
    let amount = value.getattr("amount")?;
    let predicate = value.getattr("predicate")?;
    let err =
        || invalid("A Blight payment requires one controlled creature and a fixed counter amount");
    let version = attr(py, BLIGHT, "BLIGHT_PAYMENT_VERSION")?.extract::<i64>()?;
    if !exact_int(&value.getattr("schema_version")?, version)?
        || !integer(&amount)
        || !amount.gt(0)?
        || !no_fields(value, &["requirements", "counter_name", "source_ref"])?
        || !maybe_query(&predicate)?
    {
        return Err(err());
    }
    let controller = predicate.getattr("controller")?;
    if !text(&controller)?
        || !predicate.eq(call(
            py,
            BLIGHT,
            "blight_creature_predicate",
            (controller,),
            None,
        )?)?
    {
        return Err(err());
    }
    Ok(())
}

fn validate_union(value: &Value<'_>, predicate: &Value<'_>) -> PyResult<()> {
    let controller = predicate.getattr("controller")?;
    if !value.getattr("schema_version")?.eq(2)?
        || !value.getattr("amount")?.eq(1)?
        || !text(&controller)?
        || !predicate.eq(creature_or_vehicle(&controller)?)?
    {
        return Err(invalid(
            "A sacrifice union requires one controlled creature or Vehicle",
        ));
    }
    Ok(())
}

fn creature_or_vehicle<'py>(controller: &Value<'py>) -> PyResult<Value<'py>> {
    let py = controller.py();
    let creature = choice_query(
        py,
        &fields!(py, "zones" => ("battlefield",), "types_all" => ("creature",)),
    )?;
    let vehicle = choice_query(
        py,
        &fields!(py, "zones" => ("battlefield",), "subtypes_all" => ("vehicle",)),
    )?;
    choice_query(
        py,
        &fields!(py, "zones" => ("battlefield",), "controller" => controller, "any_of" => (creature, vehicle)),
    )
}

fn zone_payment(
    value: &Value<'_>,
    kind: &str,
    predicate: &Value<'_>,
    another: bool,
) -> PyResult<()> {
    let py = value.py();
    let amount = value.getattr("amount")?;
    let zone = match kind {
        "discard" => "hand",
        "sacrifice" => "battlefield",
        _ => "graveyard",
    };
    if (kind != "exile"
        && !(amount.eq(1)?
            || kind == "discard" && amount.eq(2)?
            || kind == "sacrifice"
                && !another
                && integer(&amount)
                && amount.ge(2)?
                && amount.le(5)?))
        || !maybe_query(predicate)?
        || !predicate.getattr("zones")?.eq((zone,))?
    {
        return Err(invalid(
            "Zone payments require one closed current-object predicate",
        ));
    }
    if kind == "sacrifice" && !another && predicate.getattr("excluded_subtypes")?.eq(("demon",))? {
        let controller = predicate.getattr("controller")?;
        let args = fields!(py, "zones" => ("battlefield",), "controller" => &controller,
            "types_all" => ("creature",), "excluded_subtypes" => ("demon",));
        if text(&controller)? && predicate.eq(choice_query(py, &args)?)? {
            return Ok(());
        }
        return Err(invalid("Expected one controlled non-Demon creature"));
    }
    let args = fields!(py, "zones" => (zone,));
    for field in [
        "owner",
        "controller",
        "types_all",
        "types_any",
        "colors_all",
        "colors_any",
        "excluded_types",
        "subtypes_all",
        "subtypes_any",
        "supertypes_all",
        "token",
        "known_to_actor",
    ] {
        args.set_item(field, predicate.getattr(field)?)?;
    }
    if another {
        args.set_item("exclude_ref", predicate.getattr("exclude_ref")?)?;
    }
    let types = [BATTLEFIELD_TYPES, &["instant", "sorcery"]].concat();
    if !predicate.eq(choice_query(py, &args)?)?
        || !subset(&predicate.getattr("types_all")?, &types)?
        || !subset(&predicate.getattr("types_any")?, &types)?
        || !subset(
            &predicate.getattr("colors_all")?,
            &["W", "U", "B", "R", "G"],
        )?
        || !subset(
            &predicate.getattr("colors_any")?,
            &["W", "U", "B", "R", "G"],
        )?
    {
        return Err(invalid(
            "Zone payment predicate is outside the closed family",
        ));
    }
    let quality = || invalid("Zone payment quality is not a canonical represented characteristic");
    if !subset(
        &predicate.getattr("excluded_types")?,
        &["artifact", "creature", "land"],
    )? || !subset(
        &predicate.getattr("supertypes_all")?,
        &["basic", "legendary", "snow"],
    )? {
        return Err(quality());
    }
    for field in ["subtypes_all", "subtypes_any"] {
        for subtype in predicate.getattr(field)?.try_iter()? {
            let subtype = subtype?;
            if !creature_subtype(&subtype)?
                && !subset(
                    &tuple(py, &[subtype])?,
                    &[
                        "aura", "blood", "clue", "desert", "food", "forest", "island", "mountain",
                        "plains", "room", "swamp", "treasure",
                    ],
                )?
            {
                return Err(quality());
            }
        }
    }
    if kind == "discard"
        && (!no_fields(predicate, &["controller", "token"])?
            || truth(&predicate.getattr("subtypes_all")?)?
            || truth(&predicate.getattr("subtypes_any")?)?
            || truth(&predicate.getattr("supertypes_all")?)?)
    {
        return Err(invalid(
            "Discard costs use only the closed owned-card quality",
        ));
    }
    if kind == "exile"
        && (!text(&predicate.getattr("owner")?)?
            || !predicate.getattr("controller")?.is_none()
            || !predicate
                .getattr("token")?
                .is(&pyo3::types::PyBool::new(py, false))
            || !predicate
                .getattr("known_to_actor")?
                .is(&pyo3::types::PyBool::new(py, true)))
    {
        return Err(invalid(
            "Graveyard exile costs require known owned cards without controller restrictions",
        ));
    }
    Ok(())
}

fn validate(value: &Value<'_>) -> PyResult<()> {
    let py = value.py();
    let version = value.getattr("schema_version")?;
    let kind = value.getattr("kind")?;
    if exact_int(&version, 14)? || exact_int(&version, 15)? {
        return calculated(value, exact_int(&version, 14)?);
    }
    if exact_int(&version, 13)? {
        call(
            py,
            "quorune.rules.fractional_life_payment",
            "validate_resolved_fractional_payment_spec",
            (value,),
            None,
        )?;
        return Ok(());
    }
    if exact_int(&version, 12)? {
        call(
            py,
            "quorune.rules.repeated_object_payment",
            "validate_repeated_object_payment",
            (value,),
            None,
        )?;
        return Ok(());
    }
    let hybrid = kind.eq(attr(py, HYBRID, "HYBRID_RESOLUTION_PAYMENT_KIND")?)?;
    let hybrid_symbols = value.getattr("hybrid_symbols")?;
    if !hybrid && !empty_tuple(&hybrid_symbols)? {
        return Err(invalid("Only hybrid payments carry hybrid symbols"));
    }
    if kind.eq("blight")? {
        return blight(value);
    }
    let definitions = rule(py, "_MANDATORY_SACRIFICES")?;
    if integer(&version) && definitions.contains(&version)? {
        return mandatory_sacrifice(value, &definitions.get_item(&version)?.get_item(0)?);
    }
    if exact_int(&version, 8)? {
        return mandatory_discard(value);
    }
    let amount = value.getattr("amount")?;
    let predicate = value.getattr("predicate")?;
    if version.eq(20)? {
        let error = || invalid("The entry tap payment requires one current untapped permanent");
        if !integer(&version)
            || !kind.eq("tap")?
            || !exact_int(&amount, 1)?
            || !no_fields(value, &["requirements", "counter_name", "source_ref"])?
            || !maybe_query(&predicate)?
        {
            return Err(error());
        }
        let controller = predicate.getattr("controller")?;
        let expected = choice_query(
            py,
            &fields!(py, "zones" => ("battlefield",), "controller" => &controller, "tapped" => false),
        )?;
        if !text(&controller)? || !predicate.eq(expected)? {
            return Err(error());
        }
        return Ok(());
    }
    if kind.eq(RETURN)? {
        if !exact_int(&version, 11)?
            || !exact_int(&amount, 1)?
            || !no_fields(value, &["requirements", "counter_name", "source_ref"])?
        {
            return Err(invalid(
                "A return payment requires one controlled permanent",
            ));
        }
        call(
            py,
            "quorune.rules.controlled_return",
            "ControlledReturn",
            (predicate, 1, 1),
            None,
        )?;
        return Ok(());
    }
    let kind_text = kind.extract::<String>().unwrap_or_default();
    let another = kind_text == "sacrifice" && exact_int(&version, 6)?;
    let expected = if hybrid {
        attr(py, HYBRID, "HYBRID_RESOLUTION_PAYMENT_VERSION")?.extract::<i64>()?
    } else {
        match kind_text.as_str() {
            "source_sacrifice" => 7,
            "sacrifice" if another => 6,
            "mana_life" => 21,
            "mana_discard" => 5,
            "remove_source_counter" => 4,
            "exile" | "tap" => 3,
            _ => 2,
        }
    };
    if !exact_int(&version, expected)? {
        return Err(invalid(
            "Fixed effect payment version does not match its cost kind",
        ));
    }
    if !hybrid
        && !matches!(
            kind_text.as_str(),
            "mana"
                | "mana_life"
                | "life"
                | "discard"
                | "sacrifice"
                | "energy"
                | "exile"
                | "tap"
                | "remove_source_counter"
                | "mana_discard"
                | "source_sacrifice"
        )
    {
        return Err(invalid("Fixed effect payment kind is unsupported"));
    }
    if !integer(&amount) || !amount.gt(0)? {
        return Err(invalid("Fixed effect payment amount must be positive"));
    }
    let source = value.getattr("source_ref")?;
    let counter = value.getattr("counter_name")?;
    let requirements = value.getattr("requirements")?;
    if kind_text == "source_sacrifice" {
        if !amount.eq(1)?
            || !counter.is_none()
            || !predicate.is_none()
            || !requirements.is_none()
            || (!source.is_none() && !text(&source)?)
        {
            return Err(invalid(
                "Source sacrifice requires one bound source without another cost or predicate",
            ));
        }
        return Ok(());
    }
    if kind_text == "mana_discard" {
        if !amount.eq(1)? || !counter.is_none() || !source.is_none() {
            return Err(invalid(
                "Compound mana/discard cost requires exactly one ordinary hand card",
            ));
        }
        let mana = spec(py, "mana", &fields!(py, "requirements" => requirements))?;
        spec(py, "discard", &fields!(py, "predicate" => predicate))?;
        return set_slot(value, "requirements", &mana.getattr("requirements")?);
    }
    if kind_text == "remove_source_counter" {
        if !text(&counter)?
            || !call(
                py,
                "quorune.counter_names",
                "normalized_counter_name",
                (&counter,),
                None,
            )?
            .eq(&counter)?
            || (!source.is_none() && !text(&source)?)
        {
            return Err(invalid(
                "Source counter payments require a canonical named counter and optional current source",
            ));
        }
    } else if !counter.is_none() || !source.is_none() {
        return Err(invalid(
            "Only source counter payments carry counter and source fields",
        ));
    }
    if matches!(kind_text.as_str(), "mana" | "mana_life") || hybrid {
        let legal = basic_vector(&requirements)?;
        if kind_text == "mana_life" && legal {
            for color in COLORS {
                if !requirements
                    .get_item(*color)?
                    .eq(i64::from(*color == "GENERIC"))?
                {
                    return Err(invalid("Mixed payment requires one generic mana"));
                }
            }
        }
        let mut positive = false;
        if legal && !hybrid {
            for color in COLORS {
                positive |= truth(&requirements.get_item(*color)?)?;
            }
        }
        if !legal || (!hybrid && !positive) || !amount.eq(1)? || !predicate.is_none() {
            return Err(invalid(if hybrid {
                "Hybrid mana payment requirements are malformed"
            } else {
                "Fixed mana payments require one positive ordinary vector"
            }));
        }
        set_slot(value, "requirements", &frozen(&requirements)?)?;
        if hybrid {
            call(
                py,
                HYBRID,
                "hybrid_resolution_mana_options",
                (value.getattr("requirements")?, &hybrid_symbols),
                None,
            )?;
            set_slot(
                value,
                "hybrid_symbols",
                &tuple(py, &values(&hybrid_symbols)?)?,
            )?;
        }
    } else if !requirements.is_none() {
        return Err(invalid("Nonmana payments cannot carry mana requirements"));
    }
    if kind_text == "sacrifice" && maybe_query(&predicate)? && truth(&predicate.getattr("any_of")?)?
    {
        return validate_union(value, &predicate);
    }
    match kind_text.as_str() {
        "tap" => validate_tap(&predicate),
        "discard" | "sacrifice" | "exile" => zone_payment(value, &kind_text, &predicate, another),
        _ if !predicate.is_none() => {
            Err(invalid("Resource payments cannot carry object predicates"))
        }
        _ => Ok(()),
    }
}

fn encode<'py>(value: &Value<'py>) -> PyResult<Value<'py>> {
    let py = value.py();
    let kind = value.getattr("kind")?;
    let requirement = value.getattr("requirements")?;
    let predicate = value.getattr("predicate")?;
    let serialized = fields!(py, "schema_version" => value.getattr("schema_version")?, "kind" => &kind,
        "amount" => value.getattr("amount")?,
        "requirements" => if requirement.is_none() { requirement } else { thaw(&requirement)? },
        "predicate" => if predicate.is_none() { predicate } else { predicate.call_method0("to_dict")? });
    if kind.eq(attr(py, HYBRID, "HYBRID_RESOLUTION_PAYMENT_KIND")?)? {
        serialized.set_item(
            "hybrid_symbols",
            PyList::new(py, values(&value.getattr("hybrid_symbols")?)?)?,
        )?;
    }
    if kind.eq("remove_source_counter")? {
        serialized.set_item("counter_name", value.getattr("counter_name")?)?;
    }
    if kind.eq("remove_source_counter")? || kind.eq("source_sacrifice")? {
        serialized.set_item("source_ref", value.getattr("source_ref")?)?;
    }
    Ok(serialized.into_any())
}

fn unpack<'py>(
    value: &Value<'py>,
    mandatory: bool,
    source_fallback: bool,
    entry_tap: bool,
) -> PyResult<Bound<'py, PyDict>> {
    let py = value.py();
    let mut fields = vec![
        "schema_version",
        "kind",
        "amount",
        "requirements",
        "predicate",
    ];
    if !map(value)? {
        return Err(invalid("Fixed effect payment fields are malformed"));
    }
    let kind = get(value, "kind")?;
    let hybrid = kind.eq(attr(py, HYBRID, "HYBRID_RESOLUTION_PAYMENT_KIND")?)?;
    let counter = kind.eq("remove_source_counter")?;
    let source = counter || kind.eq("source_sacrifice")?;
    if counter {
        fields.push("counter_name");
    }
    if source {
        fields.push("source_ref");
    }
    if hybrid {
        fields.push("hybrid_symbols");
    }
    if !exact_fields(value, &fields)? {
        return Err(invalid("Fixed effect payment fields are malformed"));
    }
    let version = value.get_item("schema_version")?;
    if version.eq(20)? && !entry_tap {
        return Err(invalid(
            "The entry tap payment requires its source maintenance effect",
        ));
    }
    if version.eq(15)? {
        return Err(invalid(
            "A source-power price requires its original opponent spell occurrence",
        ));
    }
    if version.eq(19)? {
        if !source_fallback {
            return Err(invalid(
                "Mandatory creature sacrifice requires its original source fallback",
            ));
        }
    } else if (version.eq(8)? || rule(py, "_MANDATORY_SACRIFICES")?.contains(&version)?)
        && !mandatory
    {
        return Err(invalid(
            "Mandatory object payment is outside this payment's resolution scope",
        ));
    }
    let predicate = thaw(&value.get_item("predicate")?)?;
    let req = value.get_item("requirements")?;
    let kwargs = fields!(py, "kind" => kind, "amount" => value.get_item("amount")?, "schema_version" => version,
        "counter_name" => get(value, "counter_name")?, "source_ref" => get(value, "source_ref")?,
        "hybrid_symbols" => if hybrid { value.get_item("hybrid_symbols")? } else { tuple(py, &[])? },
        "requirements" => if map(&req)? { frozen(&req)? } else { req },
        "predicate" => if map(&predicate)? { attr(py, MODEL, "ObjectQuerySpec")?.call_method1("from_dict", (predicate,))? } else { predicate });
    Ok(kwargs)
}

fn mandatory(value: &Value<'_>) -> PyResult<bool> {
    let version = value.getattr("schema_version")?;
    Ok(integer(&version)
        && (version.eq(8)? || rule(value.py(), "_MANDATORY_SACRIFICES")?.contains(version)?))
}

fn mandatory_type<'py>(value: &Value<'py>) -> PyResult<Value<'py>> {
    let py = value.py();
    let version = value.getattr("schema_version")?;
    let rules = rule(py, "_MANDATORY_SACRIFICES")?;
    if rules.contains(&version)? && value.getattr("kind")?.eq("sacrifice")? {
        return rules.get_item(version)?.get_item(0);
    }
    Ok(none(py))
}

fn requirements<'py>(value: &Value<'py>) -> PyResult<Value<'py>> {
    let py = value.py();
    let kind = value.getattr("kind")?;
    let version = value.getattr("schema_version")?;
    let cap = rule(py, "FIXED_EFFECT_PAYMENT_CAPABILITY")?;
    if kind.eq("resolved_fractional_life")? {
        return tuple(
            py,
            &[
                cap,
                attr(
                    py,
                    "quorune.fractional_life_payment_model",
                    "FRACTIONAL_LIFE_PAYMENT_CAPABILITY",
                )?,
            ],
        );
    }
    let kind_name: String = kind.extract()?;
    const COMMON_ZONE: &str = "zone.change.destination_replacement";
    let mut caps = vec![cap];
    let static_caps: &[&str] = match kind_name.as_str() {
        "mana" => &[],
        "life" | "mana_life" => &["casting.additional_cost.fixed_life_payment"],
        "energy" => &["cost.energy.fixed_resolution_payment"],
        "discard" => &["choice.affected_player.fixed_discard", COMMON_ZONE],
        "sacrifice" => &["choice.affected_player.fixed_sacrifice", COMMON_ZONE],
        "exile" => &["cost.exile.owned_graveyard_resolution", COMMON_ZONE],
        "tap" => &["cost.tap.controlled_untapped_resolution"],
        "remove_source_counter" => &["cost.counter.source_fixed_resolution"],
        "source_sacrifice" => &[
            "cost.sacrifice.fixed_source_resolution",
            "choice.affected_player.fixed_sacrifice",
            COMMON_ZONE,
        ],
        "mana_discard" => &[
            "effect.choice.optional_mana_discard_payment",
            "choice.affected_player.fixed_discard",
            COMMON_ZONE,
        ],
        "blight" => {
            caps.push(attr(py, BLIGHT, "BLIGHT_CAPABILITY")?);
            &[]
        }
        RETURN => {
            caps.push(attr(
                py,
                "quorune.rules.controlled_return",
                "CONTROLLED_RETURN_CAPABILITY",
            )?);
            &[COMMON_ZONE]
        }
        _ if kind.eq(attr(py, HYBRID, "HYBRID_RESOLUTION_PAYMENT_KIND")?)? => {
            caps.push(attr(py, HYBRID, "HYBRID_RESOLUTION_PAYMENT_CAPABILITY")?);
            &[]
        }
        _ => return Err(pyo3::exceptions::PyKeyError::new_err(kind_name)),
    };
    caps.extend(static_caps.iter().map(|cap| string(py, cap)));
    caps.extend(values(&call(
        py,
        MODEL,
        "object_query_capabilities",
        (value.getattr("predicate")?,),
        None,
    )?)?);
    if kind_name == "discard" && mandatory(value)? {
        caps.push(rule(py, "MANDATORY_DISCARD_PAYMENT_CAPABILITY")?);
    }
    if !mandatory_type(value)?.is_none() {
        caps.push(
            rule(py, "_MANDATORY_SACRIFICES")?
                .get_item(&version)?
                .get_item(1)?,
        );
    }
    if kind_name == "sacrifice" && version.eq(6)? {
        caps.push(rule(py, "ANOTHER_SACRIFICE_PAYMENT_CAPABILITY")?);
    }
    if version.eq(12)? {
        caps.push(string(py, "cost.object.repeated_resolution"));
    }
    if version.eq(20)? {
        caps.push(rule(py, "ENTRY_PERMANENT_TAP_PAYMENT_CAPABILITY")?);
    }
    tuple(py, &caps)
}

#[pyclass(module = "_quorune_rules_native")]
pub struct FixedEffectPaymentModel;

#[pymethods]
impl FixedEffectPaymentModel {
    #[staticmethod]
    fn optional_mixed_price(cost: &str, body: &str) -> Option<&'static str> {
        (cost == "pay {1} and 1 life" && body == "draw a card.").then_some("{1}")
    }

    #[staticmethod]
    fn validate(value: &Value<'_>) -> PyResult<()> {
        validate(value)
    }
    #[staticmethod]
    fn mandatory(value: &Value<'_>) -> PyResult<bool> {
        mandatory(value)
    }
    #[staticmethod]
    fn mandatory_type<'py>(value: &Value<'py>) -> PyResult<Value<'py>> {
        mandatory_type(value)
    }
    #[staticmethod]
    fn encode<'py>(value: &Value<'py>) -> PyResult<Value<'py>> {
        encode(value)
    }
    #[staticmethod]
    fn unpack<'py>(
        value: &Value<'py>,
        mandatory: bool,
        source_fallback: bool,
        entry_tap: bool,
    ) -> PyResult<Bound<'py, PyDict>> {
        unpack(value, mandatory, source_fallback, entry_tap)
    }
    #[staticmethod]
    fn capabilities<'py>(value: &Value<'py>) -> PyResult<Value<'py>> {
        requirements(value)
    }
    #[staticmethod]
    fn creature_or_vehicle<'py>(controller: &Value<'py>) -> PyResult<Value<'py>> {
        creature_or_vehicle(controller)
    }
    #[staticmethod]
    fn sacrifice_predicate<'py>(
        controller: &Value<'py>,
        kind: &Value<'py>,
    ) -> PyResult<Value<'py>> {
        controlled_predicate(controller, kind)
    }
}
