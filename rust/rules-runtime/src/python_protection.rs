//! Protection source projection and DEBT adjudication through the canonical host.

use pyo3::exceptions::{PyTypeError, PyValueError};
use pyo3::prelude::*;
use pyo3::types::{PyFloat, PyFrozenSet, PyInt};

use crate::python_scalar_bridge::{
    Value, attr, call, fields, get, sequence, string, truth, tuple, values,
};

const PROTECTION: &str = "quorune.protection";
const FRAGMENTS: &str = "quorune.ability_fragments";

fn verdict<'py>(py: Python<'py>, name: &str) -> PyResult<Value<'py>> {
    attr(py, PROTECTION, "ProtectionVerdict")?.getattr(name)
}

fn transformed_terms<'py>(value: &Value<'py>, method: &str) -> PyResult<Bound<'py, PyFrozenSet>> {
    let py = value.py();
    let mut seen = Vec::new();
    for row in value.try_iter()? {
        seen.push(call(py, "builtins", "str", (row?,), None)?.call_method0(method)?);
    }
    PyFrozenSet::new(py, seen)
}

fn fields_with_default<'py>(
    data: &Value<'py>,
    field: &str,
    default: &Value<'py>,
) -> PyResult<Value<'py>> {
    data.call_method1("get", (field, default))
}

fn source_from_characteristics<'py>(
    class: &Value<'py>,
    value: &Value<'py>,
) -> PyResult<Value<'py>> {
    let py = value.py();
    let type_line = get(value, "type_line")?;
    let type_line = if truth(&type_line)? {
        call(py, "builtins", "str", (type_line,), None)?
    } else {
        string(py, "")
    };
    let parts = call(
        py,
        "quorune.characteristic_evaluation",
        "type_parts",
        (type_line,),
        None,
    )?;
    let types = fields_with_default(
        value,
        "card_types",
        &fields_with_default(value, "types", &parts.get_item(0)?)?,
    )?;
    let subtypes = fields_with_default(value, "subtypes", &parts.get_item(1)?)?;
    let supertype_values = fields_with_default(value, "supertypes", &parts.get_item(2)?)?;
    let raw_amount = fields_with_default(value, "mana_value", &get(value, "cmc")?)?;
    let mana_value = if (raw_amount.get_type().is(&py.get_type::<PyInt>())
        || raw_amount.get_type().is(&py.get_type::<PyFloat>()))
        && raw_amount.ge(0)?
        && truth(&call(py, "math", "isfinite", (&raw_amount,), None)?)?
    {
        call(py, "builtins", "float", (raw_amount,), None)?
    } else {
        py.None().into_bound(py)
    };
    let raw_colors = fields_with_default(value, "colors", &tuple(py, &[])?)?;
    let colors = transformed_terms(&raw_colors, "upper")?;
    let all_colors_recognized = colors.iter().all(|color| {
        color
            .extract::<String>()
            .is_ok_and(|name| matches!(name.as_str(), "W" | "U" | "B" | "R" | "G"))
    });
    let kwargs = fields!(py, "colors" => colors, "card_types" => transformed_terms(&types, "casefold")?,
        "subtypes" => transformed_terms(&subtypes, "casefold")?, "supertypes" => transformed_terms(&supertype_values, "casefold")?,
        "mana_value" => mana_value, "color_facts_known" => value.contains("colors")? && all_colors_recognized);
    class.call((), Some(&kwargs))
}

fn source_card_and_player<'py>(
    host: &Value<'py>,
    source_ref: &Value<'py>,
) -> PyResult<(Value<'py>, Value<'py>)> {
    let py = host.py();
    let missing = || py.None().into_bound(py);
    if !truth(source_ref)? {
        return Ok((missing(), missing()));
    }
    let state = host.getattr("state")?;
    let cards = state.getattr("cards")?;
    for card in cards.call_method0("values")?.try_iter()? {
        let card = card?;
        if card.getattr("ref")?.eq(source_ref)? {
            let zone: String = card.getattr("zone")?.extract()?;
            let player = card.getattr(if matches!(zone.as_str(), "battlefield" | "stack") {
                "controller"
            } else {
                "owner"
            })?;
            return Ok((card, player));
        }
    }
    for stack in state.getattr("stack")?.try_iter()? {
        let stack = stack?;
        if !stack.getattr("ref")?.eq(source_ref)? {
            continue;
        }
        let mut id = stack.getattr("card_object_id")?;
        if !truth(&id)? {
            id = stack.getattr("source_object_id")?;
        }
        let card = if truth(&id)? {
            cards.call_method1("get", (id,))?
        } else {
            missing()
        };
        return Ok((card, stack.getattr("controller")?));
    }
    Ok((missing(), missing()))
}

fn types_include(source: &Value<'_>, available: &str, requested: &Value<'_>) -> PyResult<bool> {
    let available = source.getattr(available)?;
    for value in requested.try_iter()? {
        if !available.contains(value?)? {
            return Ok(false);
        }
    }
    Ok(true)
}

fn predicate_verdict<'py>(spec: &Value<'py>, source: &Value<'py>) -> PyResult<Value<'py>> {
    let py = source.py();
    for (required, available) in [
        ("types_all", "card_types"),
        ("subtypes_all", "subtypes"),
        ("supertypes_all", "supertypes"),
    ] {
        if !types_include(source, available, &spec.getattr(required)?)? {
            return verdict(py, "ALLOWED");
        }
    }
    let subtypes = source.getattr("subtypes")?;
    for excluded in spec.getattr("excluded_subtypes")?.try_iter()? {
        if subtypes.contains(excluded?)? {
            return verdict(py, "ALLOWED");
        }
    }
    let color_count = source.getattr("colors")?.len()?;
    let color_condition = spec.getattr("color_count")?;
    let zero_colors = color_condition.eq("colorless")?;
    if zero_colors && !truth(&source.getattr("color_facts_known")?)? {
        return verdict(py, "UNRESOLVED");
    }
    if (zero_colors && color_count != 0)
        || (color_condition.eq("colored")? && color_count == 0)
        || (color_condition.eq("monocolored")? && color_count != 1)
        || (color_condition.eq("multicolored")? && color_count < 2)
    {
        return verdict(py, "ALLOWED");
    }
    let min = spec.getattr("minimum_mana_value")?;
    let max = spec.getattr("maximum_mana_value")?;
    if !min.is_none() || !max.is_none() {
        let mv = source.getattr("mana_value")?;
        if mv.is_none() {
            return verdict(py, "UNRESOLVED");
        }
        if (!min.is_none() && mv.lt(min)?) || (!max.is_none() && mv.gt(max)?) {
            return verdict(py, "ALLOWED");
        }
    }
    verdict(py, "BLOCKED")
}

fn is_untyped_keyword(value: &Value<'_>) -> PyResult<bool> {
    let py = value.py();
    let keywords = fields_with_default(value, "keywords", &tuple(py, &[])?)?;
    for keyword in keywords.try_iter()? {
        if call(py, "builtins", "str", (keyword?,), None)?
            .call_method0("casefold")?
            .eq("protection")?
        {
            return Ok(true);
        }
    }
    Ok(false)
}

fn typed_protection<'py>(value: &Value<'py>) -> PyResult<Option<Value<'py>>> {
    let py = value.py();
    let raw = fields_with_default(value, "ability_fragments", &tuple(py, &[])?)?;
    if !sequence(&raw) {
        return Ok(None);
    }
    let read = attr(py, FRAGMENTS, "ability_fragment_from_dict")?;
    let error_type = attr(py, FRAGMENTS, "AbilityFragmentError")?;
    let mut parsed = Vec::new();
    for fragment in raw.try_iter()? {
        match read.call1((fragment?,)) {
            Ok(value) => parsed.push(value),
            Err(err)
                if err.is_instance_of::<PyTypeError>(py) || err.matches(py, &error_type)? =>
            {
                return Ok(None);
            }
            Err(err) => return Err(err),
        }
    }
    Ok(Some(call(
        py,
        FRAGMENTS,
        "protection_specs",
        (tuple(py, &parsed)?,),
        None,
    )?))
}

fn evaluate<'py>(
    protected: &Value<'py>,
    source: &Value<'py>,
    aura: &Value<'py>,
    attachment: &Value<'py>,
    simultaneous: &Value<'py>,
    source_player: &Value<'py>,
) -> PyResult<Value<'py>> {
    let py = protected.py();
    let Some(mut specs) = typed_protection(protected)? else {
        return verdict(py, "UNRESOLVED");
    };
    let had_specs = truth(&specs)?;
    if !aura.is_none() || !attachment.is_none() || truth(simultaneous)? {
        let kwargs = fields!(py, "retaining_aura" => aura, "retaining_attachment" => attachment, "simultaneous_sources" => simultaneous);
        match call(
            py,
            "quorune.protection_attachment_exceptions",
            "protection_specs_for_current_attachment",
            (specs,),
            Some(&kwargs),
        ) {
            Ok(filter) => specs = filter,
            Err(error) if error.is_instance_of::<PyValueError>(py) => {
                return verdict(py, "UNRESOLVED");
            }
            Err(error) => return Err(error),
        }
    }
    if !truth(&specs)? {
        return verdict(
            py,
            if !had_specs && is_untyped_keyword(protected)? {
                "UNRESOLVED"
            } else {
                "ALLOWED"
            },
        );
    }
    let all = attr(py, FRAGMENTS, "ProtectionQualityKind")?;
    let everything = all.getattr("EVERYTHING")?;
    let blocked = verdict(py, "BLOCKED")?;
    let unknown = verdict(py, "UNRESOLVED")?;
    let specs = values(&specs)?;
    for spec in &specs {
        if spec.getattr("quality_kind")?.is(&everything) {
            return Ok(blocked);
        }
    }
    let mut unresolved = false;
    let player_kind = all.getattr("PLAYER")?;
    let predicate_kind = all.getattr("PREDICATE")?;
    let domains = [
        (all.getattr("COLOR")?, "colors"),
        (all.getattr("CARD_TYPE")?, "card_types"),
        (all.getattr("SUBTYPE")?, "subtypes"),
    ];
    for spec in specs {
        let kind = spec.getattr("quality_kind")?;
        let term = spec.getattr("quality")?;
        if kind.is(&player_kind) {
            if source_player.eq(term)? {
                return Ok(blocked);
            }
            unresolved |= source_player.is_none();
        } else if source.is_none() {
            unresolved = true;
        } else if kind.is(&predicate_kind) {
            let result = predicate_verdict(&spec.getattr("source_predicate")?, source)?;
            if result.is(&blocked) {
                return Ok(result);
            }
            unresolved |= result.is(&unknown);
        } else {
            for (expected, domain) in &domains {
                if kind.is(expected) && source.getattr(*domain)?.contains(&term)? {
                    return Ok(blocked);
                }
            }
        }
    }
    if unresolved {
        Ok(unknown)
    } else {
        verdict(py, "ALLOWED")
    }
}

#[pyclass]
pub(crate) struct TypedProtection;

#[pymethods]
impl TypedProtection {
    #[staticmethod]
    fn from_characteristics<'py>(class: &Value<'py>, value: &Value<'py>) -> PyResult<Value<'py>> {
        source_from_characteristics(class, value)
    }
    #[staticmethod]
    fn source_characteristics_for_ref<'py>(
        host: &Value<'py>,
        source_ref: &Value<'py>,
    ) -> PyResult<Value<'py>> {
        let (card, _player) = source_card_and_player(host, source_ref)?;
        if card.is_none() {
            Ok(card)
        } else {
            host.call_method1("_effective_card_data", (card,))
        }
    }
    #[staticmethod]
    fn protection_verdict<'py>(
        protected: &Value<'py>,
        source: &Value<'py>,
        aura: &Value<'py>,
        attachment: &Value<'py>,
        simultaneous: &Value<'py>,
        source_player: &Value<'py>,
    ) -> PyResult<Value<'py>> {
        evaluate(
            protected,
            source,
            aura,
            attachment,
            simultaneous,
            source_player,
        )
    }
    #[staticmethod]
    fn protection_verdict_for_damage<'py>(
        protected: &Value<'py>,
        damage: &Value<'py>,
    ) -> PyResult<Value<'py>> {
        let py = protected.py();
        let mut normalized = Vec::new();
        for name in ["colors", "types", "subtypes", "supertypes"] {
            normalized.push(PyFrozenSet::new(py, values(&damage.getattr(name)?)?)?);
        }
        let mut controller = damage.getattr("controller")?;
        if !truth(&controller)? {
            controller = damage.getattr("owner")?;
        }
        let kwargs = fields!(py, "colors" => &normalized[0], "card_types" => &normalized[1], "subtypes" => &normalized[2],
            "supertypes" => &normalized[3], "mana_value" => damage.getattr("mana_value")?);
        let source = call(py, PROTECTION, "ProtectionSource", (), Some(&kwargs))?;
        evaluate(
            protected,
            &source,
            &py.None().into_bound(py),
            &py.None().into_bound(py),
            &tuple(py, &[])?,
            &controller,
        )
    }
    #[staticmethod]
    fn protection_verdict_for_ref<'py>(
        host: &Value<'py>,
        protected: &Value<'py>,
        reference: &Value<'py>,
        source_player: &Value<'py>,
        retaining: &Value<'py>,
    ) -> PyResult<Value<'py>> {
        let py = host.py();
        let (card, controller) = source_card_and_player(host, reference)?;
        let source = if card.is_none() {
            card
        } else {
            source_from_characteristics(
                &attr(py, PROTECTION, "ProtectionSource")?,
                &host.call_method1("_effective_card_data", (card,))?,
            )?
        };
        evaluate(
            protected,
            &source,
            &py.None().into_bound(py),
            retaining,
            &tuple(py, &[])?,
            if source_player.is_none() {
                &controller
            } else {
                source_player
            },
        )
    }
    #[staticmethod]
    fn protection_fragments_to_dicts<'py>(source: &Value<'py>) -> PyResult<Vec<Value<'py>>> {
        let writer = attr(source.py(), FRAGMENTS, "ability_fragment_to_dict")?;
        source
            .try_iter()?
            .map(|fragment| writer.call1((fragment?,)))
            .collect()
    }
}
