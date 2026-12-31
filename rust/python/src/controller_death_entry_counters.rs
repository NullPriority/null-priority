//! Whole external creature-entry counter grammar and trusted source amounts.

use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use pyo3::types::{PyBool, PyDict, PyInt, PyString};

type Object<'py> = Bound<'py, PyAny>;
const DEATHS: &str = "controller_creature_deaths_this_turn";
const CURRENT_SUBTYPE_COUNT: &str = "controlled_subtype_already_present";
const AMOUNTS: &[&str] = &[
    "fixed_one",
    "fixed_two",
    "fixed_one_loyalty",
    "source_power",
    "source_toughness",
    "source_plus_one_counters",
    DEATHS,
    CURRENT_SUBTYPE_COUNT,
];
const FIXED: &str = r"Each other (?P<kind>non-[A-Za-z-]+ |[A-Za-z-]+ )?creature you control enters with an additional \+1/\+1 counter on it";
const SUBTYPE_ENTRY: &str = r"Each (?P<subtype>[A-Za-z][A-Za-z'’-]*) you control enters with an additional \+1/\+1 counter on it";
const COUNTERS: &str = r"Each other creature you control enters with an additional X \+1/\+1 counters on it, where X is the number of \+1/\+1 counters on this creature";

fn exact_integer(value: &Object<'_>, literal: i64) -> bool {
    value.is_exact_instance_of::<PyInt>() && value.extract::<i64>().ok() == Some(literal)
}

fn text(value: &Object<'_>) -> Option<String> {
    if !value.is_exact_instance_of::<PyString>() {
        return None;
    }
    value.extract::<String>().ok()
}

#[pyfunction]
fn native_validate_external_entry_counter(
    amount: &Object<'_>,
    required: &Object<'_>,
    excluded: &Object<'_>,
    mutant: &Object<'_>,
    version: &Object<'_>,
    canonical_subtype: &Object<'_>,
) -> PyResult<()> {
    let invalid =
        || PyValueError::new_err("External entry-counter amount or version is unsupported");
    let amount = text(amount)
        .filter(|kind| AMOUNTS.contains(&kind.as_str()))
        .ok_or_else(invalid)?;
    let subtype_only = exact_integer(version, 2);
    let colorless_two = exact_integer(version, 3);
    let planeswalker_loyalty = exact_integer(version, 4);
    if (!exact_integer(version, 1) && !subtype_only && !colorless_two && !planeswalker_loyalty)
        || !mutant.is_exact_instance_of::<PyBool>()
    {
        return Err(invalid());
    }
    for subtype in [required, excluded] {
        if !subtype.is_none()
            && (!subtype.is_exact_instance_of::<PyString>()
                || !subtype.eq(canonical_subtype.call1((subtype,))?)?)
        {
            return Err(PyValueError::new_err(
                "External entry counters require canonical creature subtypes",
            ));
        }
    }
    let qualified = !required.is_none() || !excluded.is_none();
    if colorless_two && (qualified || mutant.is_truthy()? || amount != "fixed_two") {
        return Err(PyValueError::new_err(
            "External colorless entry counters require fixed two and no subtype qualifiers",
        ));
    }
    if amount == "fixed_two" && !colorless_two {
        return Err(PyValueError::new_err(
            "Fixed-two external entry counters require the colorless schema version",
        ));
    }
    if planeswalker_loyalty && (qualified || mutant.is_truthy()? || amount != "fixed_one_loyalty") {
        return Err(PyValueError::new_err(
            "External planeswalker loyalty entry counters require fixed one loyalty and no subtype qualifiers",
        ));
    }
    if amount == "fixed_one_loyalty" && !planeswalker_loyalty {
        return Err(PyValueError::new_err(
            "Fixed-one loyalty entry counters require the planeswalker schema version",
        ));
    }
    if subtype_only
        && (required.is_none()
            || !excluded.is_none()
            || mutant.is_truthy()?
            || amount != "fixed_one")
    {
        return Err(PyValueError::new_err(
            "External subtype-only entry counters require one positive subtype and a fixed counter",
        ));
    }
    if !required.is_none() && !excluded.is_none() {
        return Err(PyValueError::new_err(
            "External entry-counter subtype relations cannot be combined",
        ));
    }
    if amount == CURRENT_SUBTYPE_COUNT && (required.is_none() || !excluded.is_none()) {
        return Err(PyValueError::new_err(
            "Counted entries require exactly one common registered subtype",
        ));
    }
    if qualified && amount != "fixed_one" && amount != CURRENT_SUBTYPE_COUNT {
        return Err(PyValueError::new_err(
            "Qualified external counter amounts require the fixed-one owner",
        ));
    }
    if mutant.is_truthy()? && (amount != "source_power" || qualified) {
        return Err(PyValueError::new_err(
            "Mutant entry accompanies the unqualified source-power instruction",
        ));
    }
    Ok(())
}

#[pyfunction]
fn native_external_entry_wire<'py>(
    py: Python<'py>,
    amount: &Object<'py>,
    required: &Object<'py>,
    excluded: &Object<'py>,
    mutant: &Object<'py>,
    version: &Object<'py>,
) -> PyResult<Bound<'py, PyDict>> {
    let value = PyDict::new(py);
    value.set_item("schema_version", version)?;
    value.set_item("amount_source", amount)?;
    value.set_item("required_subtype", required)?;
    value.set_item("excluded_subtype", excluded)?;
    value.set_item("add_mutant", mutant)?;
    Ok(value)
}

type ParsedEntry = (i64, String, Option<String>, Option<String>, bool);

fn fixed(version: i64) -> ParsedEntry {
    (version, "fixed_one".into(), None, None, false)
}

fn matched<'py>(regex: &Object<'py>, pattern: &str, material: &str) -> PyResult<Object<'py>> {
    regex.call_method1("fullmatch", (pattern, material, regex.getattr("I")?))
}

#[pyfunction]
fn native_external_entry_amount_text(
    material: &str,
    regex: &Object<'_>,
    source_name: &Object<'_>,
    source_reference: &Object<'_>,
    canonical_subtype: &Object<'_>,
) -> PyResult<Option<ParsedEntry>> {
    let graveyard = matched(
        regex,
        r"As long as this creature is in your graveyard, each (?P<subtype>[A-Za-z][A-Za-z '’-]*) creature you control enters with an additional \+1/\+1 counter on it",
        material,
    )?;
    if !graveyard.is_none() {
        let subtype = canonical_subtype
            .call1((graveyard.get_item("subtype")?,))?
            .extract::<Option<String>>()?;
        return Ok(subtype.map(|name| (7, "fixed_one".into(), Some(name), None, false)));
    }
    if material.eq_ignore_ascii_case(
        "other creatures you control enter with an additional +1/+1 counter on them",
    ) {
        return Ok(Some(fixed(1)));
    }
    if material.eq_ignore_ascii_case("each other creature you control of the chosen type enters with an additional +1/+1 counter on it") {
        return Ok(Some(fixed(2)));
    }
    if material.eq_ignore_ascii_case(
        "each planeswalker you control enters with an additional loyalty counter on it",
    ) {
        return Ok(Some((9, "fixed_one_loyalty".into(), None, None, false)));
    }
    if material.eq_ignore_ascii_case(
        "colorless creatures you control enter with two additional +1/+1 counters on them",
    ) {
        return Ok(Some((8, "fixed_two".into(), None, None, false)));
    }
    if material.eq_ignore_ascii_case(
        "each other nontoken creature you control enters with an additional +1/+1 counter on it",
    ) {
        return Ok(Some(fixed(3)));
    }
    if material.eq_ignore_ascii_case("nontoken creatures you control enter with an additional +1/+1 counter on them for each creature that died under your control this turn") {
        return Ok(Some((4, DEATHS.into(), None, None, false)));
    }
    let counted = matched(
        regex,
        r"Each other (?P<entrant>[A-Za-z][A-Za-z '’-]*) you control enters with an additional \+1/\+1 counter on it for each (?P<existing>[A-Za-z][A-Za-z '’-]*) you already control",
        material,
    )?;
    if !counted.is_none() {
        let entered = canonical_subtype.call1((counted.get_item("entrant")?,))?;
        let existing = canonical_subtype.call1((counted.get_item("existing")?,))?;
        if !entered.is_none() && entered.eq(existing)? {
            return Ok(Some((
                5,
                CURRENT_SUBTYPE_COUNT.into(),
                entered.extract()?,
                None,
                false,
            )));
        }
        return Ok(None);
    }
    let subtype_entry = matched(regex, SUBTYPE_ENTRY, material)?;
    if !subtype_entry.is_none() {
        let subtype = canonical_subtype
            .call1((subtype_entry.get_item("subtype")?,))?
            .extract::<Option<String>>()?;
        return Ok(subtype.map(|name| (6, "fixed_one".into(), Some(name), None, false)));
    }
    let source_pattern = source_reference
        .call1((source_name,))?
        .getattr("regex_pattern")?
        .extract::<String>()?;
    let candidate = matched(regex, FIXED, material)?;
    if !candidate.is_none() {
        let kind = candidate
            .get_item("kind")?
            .extract::<Option<String>>()?
            .unwrap_or_default();
        let kind = kind.trim();
        let mut result = fixed(1);
        if !kind.is_empty() {
            let negative = kind
                .get(..4)
                .is_some_and(|prefix| prefix.eq_ignore_ascii_case("non-"));
            let leaf = if negative { &kind[4..] } else { kind };
            let Some(subtype) = canonical_subtype
                .call1((leaf,))?
                .extract::<Option<String>>()?
            else {
                return Ok(None);
            };
            if negative {
                result.3 = Some(subtype);
            } else {
                result.2 = Some(subtype);
            }
        }
        return Ok(Some(result));
    }
    let pattern = format!(
        r"Each other creature you control enters with a number of additional \+1/\+1 counters on it equal to (?:this creature['’]s|{source_pattern}['’]s) (?P<stat>power|toughness)(?P<mutant> and as a Mutant in addition to its other types)?"
    );
    let stat = matched(regex, &pattern, material)?;
    if !stat.is_none() {
        let attribute = stat
            .get_item("stat")?
            .extract::<String>()?
            .to_ascii_lowercase();
        let mutant = stat.get_item("mutant")?.is_truthy()?;
        if mutant && attribute != "power" {
            return Ok(None);
        }
        return Ok(Some((1, format!("source_{attribute}"), None, None, mutant)));
    }
    if !matched(regex, COUNTERS, material)?.is_none() {
        return Ok(Some((
            1,
            "source_plus_one_counters".into(),
            None,
            None,
            false,
        )));
    }
    Ok(None)
}

#[pyfunction]
#[pyo3(signature=(host, source, amount, required_subtype=None))]
fn native_external_entry_source_amount<'py>(
    host: &Object<'py>,
    source: &Object<'py>,
    amount: &str,
    required_subtype: Option<&str>,
) -> PyResult<Object<'py>> {
    match amount {
        "fixed_one" | "fixed_one_loyalty" => Ok(1i64.into_pyobject(host.py())?.into_any()),
        "fixed_two" => Ok(2i64.into_pyobject(host.py())?.into_any()),
        "source_plus_one_counters" => source
            .getattr("counters")?
            .call_method1("get", ("+1/+1", 0i64)),
        "source_power" => {
            host.call_method1("_numeric_stat", (source.getattr("object_id")?, "power"))
        }
        "source_toughness" => {
            host.call_method1("_numeric_stat", (source.getattr("object_id")?, "toughness"))
        }
        CURRENT_SUBTYPE_COUNT => {
            let subtype = required_subtype
                .ok_or_else(|| PyValueError::new_err("Missing controlled subtype"))?;
            let controller = source.getattr("controller")?;
            let state = host.getattr("state")?;
            let mut count = 0usize;
            for card in state.getattr("cards")?.call_method0("values")?.try_iter()? {
                let card = card?;
                if !card.getattr("zone")?.eq("battlefield")?
                    || card.getattr("phased_out")?.is_truthy()?
                    || !card.getattr("controller")?.eq(&controller)?
                {
                    continue;
                }
                let effective = host.call_method1("_effective_card_data", (&card,))?;
                let types =
                    host.call_method1("_type_parts", (effective.get_item("type_line")?,))?;
                if types.get_item(1)?.contains(subtype)? {
                    count += 1;
                }
            }
            Ok(count.into_pyobject(host.py())?.into_any())
        }
        DEATHS => {
            let state = host.getattr("state")?;
            let history = state.getattr("turn_history")?;
            let mut count = 0usize;
            if !history.is_none()
                && exact_integer(&history.getattr("permanent_death_history_version")?, 1)
                && history
                    .getattr("turn_sequence")?
                    .eq(state.getattr("turn_sequence")?)?
            {
                let controller = source.getattr("controller")?;
                for event in history.getattr("events")?.try_iter()? {
                    let row = event?;
                    if row.getattr("kind")?.eq("permanent_died")?
                        && row.getattr("actor")?.eq(&controller)?
                        && row.getattr("types")?.contains("creature")?
                    {
                        count += 1;
                    }
                }
            }
            Ok(count.into_pyobject(host.py())?.into_any())
        }
        _ => Err(PyValueError::new_err(
            "External entry counter needs its declared source amount",
        )),
    }
}

#[pyfunction]
fn native_other_controlled_creature_counter_increment(text: &str) -> bool {
    text.split_whitespace()
        .collect::<Vec<_>>()
        .join(" ")
        .eq_ignore_ascii_case(concat!(
            "If one or more +1/+1 counters would be put on another creature you control, ",
            "that many plus one +1/+1 counters are put on it instead."
        ))
}

#[pyfunction]
fn is_other_squirrel_or_food_entry_counters_text(text: &str) -> bool {
    text.eq_ignore_ascii_case(concat!(
        "When this creature enters, put a +1/+1 counter on it for each other ",
        "Squirrel and/or Food you control."
    ))
}

pub(crate) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(
        is_other_squirrel_or_food_entry_counters_text,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        native_validate_external_entry_counter,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(native_external_entry_wire, module)?)?;
    module.add_function(wrap_pyfunction!(
        native_other_controlled_creature_counter_increment,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(native_external_entry_amount_text, module)?)?;
    module.add_function(wrap_pyfunction!(
        native_external_entry_source_amount,
        module
    )?)?;
    Ok(())
}
