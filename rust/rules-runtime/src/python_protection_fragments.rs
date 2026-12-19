//! Closed protective fragment grammar, codecs, and source-predicate validation.

use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use pyo3::types::{PyDict, PyInt, PyString};

use crate::python_scalar_bridge::{
    Value, attr, call, exact_fields, fields, get, map, optional, string, truth, tuple, values,
};

const MODEL: &str = "quorune.ability_fragments";
const SOURCE_FIELDS: &[&str] = &[
    "types_all",
    "subtypes_all",
    "excluded_subtypes",
    "supertypes_all",
    "color_count",
    "minimum_mana_value",
    "maximum_mana_value",
];
const COLORS: &[&str] = &["colored", "monocolored", "multicolored", "colorless"];

fn error(py: Python<'_>, message: &str) -> PyErr {
    match attr(py, MODEL, "AbilityFragmentError").and_then(|kind| kind.call1((message,))) {
        Ok(value) => PyErr::from_value(value),
        Err(error) => error,
    }
}

fn normalized_terms<'py>(
    value: &Value<'py>,
    field: &str,
    allowed: &Value<'py>,
) -> PyResult<Value<'py>> {
    let py = value.py();
    let kwargs = fields!(py, "field_name" => field, "allowed" => allowed);
    call(
        py,
        MODEL,
        "_normalized_protection_terms",
        (value.getattr(field)?,),
        Some(&kwargs),
    )
}

fn set_attr(value: &Value<'_>, field: &str, item: &Value<'_>) -> PyResult<()> {
    attr(value.py(), "builtins", "object")?.call_method1("__setattr__", (value, field, item))?;
    Ok(())
}

fn frozen_set<'py>(py: Python<'py>, rows: &[Value<'py>]) -> PyResult<Value<'py>> {
    call(py, "builtins", "frozenset", (tuple(py, rows)?,), None)
}

fn validate_source(value: &Value<'_>) -> PyResult<()> {
    let py = value.py();
    let types = normalized_terms(value, "types_all", &attr(py, MODEL, "_CARD_TYPES")?)?;
    set_attr(value, "types_all", &types)?;
    let mut allowed_subtypes = values(&attr(py, MODEL, "_PROTECTION_NONCREATURE_SUBTYPES")?)?;
    let canonical = attr(py, MODEL, "canonical_creature_subtype")?;
    for field in ["subtypes_all", "excluded_subtypes"] {
        for raw in value.getattr(field)?.try_iter()? {
            let kind = canonical.call1((raw?,))?;
            if !kind.is_none() {
                allowed_subtypes.push(kind);
            }
        }
    }
    let allowed = frozen_set(py, &allowed_subtypes)?;
    let subtypes = normalized_terms(value, "subtypes_all", &allowed)?;
    let excluded = normalized_terms(value, "excluded_subtypes", &allowed)?;
    set_attr(value, "subtypes_all", &subtypes)?;
    set_attr(value, "excluded_subtypes", &excluded)?;
    for subtype in subtypes.try_iter()? {
        if excluded.contains(subtype?)? {
            return Err(error(
                py,
                "Protection source predicate subtype requirements conflict",
            ));
        }
    }
    let supertypes = normalized_terms(
        value,
        "supertypes_all",
        &attr(py, MODEL, "_PROTECTION_SUPERTYPES")?,
    )?;
    set_attr(value, "supertypes_all", &supertypes)?;
    let colors = value.getattr("color_count")?;
    if !colors.is_none()
        && !colors
            .extract::<String>()
            .is_ok_and(|name| COLORS.contains(&name.as_str()))
    {
        return Err(error(
            py,
            "Protection source predicate color count is unsupported",
        ));
    }
    let min = value.getattr("minimum_mana_value")?;
    let max = value.getattr("maximum_mana_value")?;
    if !min.is_none() && (!min.get_type().is(&py.get_type::<PyInt>()) || min.lt(0)?) {
        return Err(error(
            py,
            "Protection source predicate mana value must be nonnegative",
        ));
    }
    if !max.is_none()
        && (!max.get_type().is(&py.get_type::<PyInt>()) || max.lt(0)? || !min.is_none())
    {
        return Err(error(
            py,
            "Protection source predicate requires one nonnegative mana-value bound",
        ));
    }
    if min.is_none()
        && max.is_none()
        && colors.is_none()
        && !truth(&types)?
        && !truth(&subtypes)?
        && !truth(&excluded)?
        && !truth(&supertypes)?
    {
        return Err(error(
            py,
            "Protection source predicate must constrain characteristics",
        ));
    }
    Ok(())
}

fn quality_variant<'py>(py: Python<'py>, name: &str) -> PyResult<Value<'py>> {
    attr(py, MODEL, "ProtectionQualityKind")?.getattr(name)
}

fn protection_spec<'py>(
    py: Python<'py>,
    variant: &str,
    quality: Option<Value<'py>>,
    predicate: Option<Value<'py>>,
) -> PyResult<Value<'py>> {
    let kwargs = PyDict::new(py);
    if let Some(predicate) = predicate {
        kwargs.set_item("schema_version", 2)?;
        kwargs.set_item("source_predicate", predicate)?;
    } else if variant == "NAME" {
        kwargs.set_item("schema_version", 6)?;
    }
    call(
        py,
        MODEL,
        "ProtectionSpec",
        (
            quality_variant(py, variant)?,
            quality.unwrap_or_else(|| py.None().into_bound(py)),
        ),
        Some(&kwargs),
    )
}

fn standard_predicate<'py>(py: Python<'py>, kwargs: &Bound<'py, PyDict>) -> PyResult<Value<'py>> {
    protection_spec(
        py,
        "PREDICATE",
        None,
        Some(call(
            py,
            MODEL,
            "ProtectionSourcePredicateSpec",
            (),
            Some(kwargs),
        )?),
    )
}

fn match_text<'py>(py: Python<'py>, pattern: &str, text: &str) -> PyResult<Option<Value<'py>>> {
    Ok(optional(call(
        py,
        "re",
        "fullmatch",
        (pattern, text, attr(py, "re", "IGNORECASE")?),
        None,
    )?))
}

fn canonical_subtype<'py>(value: &Value<'py>) -> PyResult<Value<'py>> {
    call(
        value.py(),
        MODEL,
        "_singular_protection_subtype",
        (value,),
        None,
    )
}

fn predicate_from_text<'py>(py: Python<'py>, quality: &str) -> PyResult<Option<Value<'py>>> {
    if matches!(quality, "monocolored" | "multicolored" | "colorless") {
        return Ok(Some(standard_predicate(
            py,
            &fields!(py, "color_count" => quality),
        )?));
    }
    if quality == "snow" {
        return Ok(Some(standard_predicate(
            py,
            &fields!(py, "supertypes_all" => ("snow",)),
        )?));
    }
    for (pattern, key) in [
        (
            r"mana value (?P<amount>\d+) or greater",
            "minimum_mana_value",
        ),
        (
            r"mana value (?P<amount>[0-9]+) or less",
            "maximum_mana_value",
        ),
    ] {
        if let Some(parsed) = match_text(py, pattern, quality)? {
            let bound = call(py, "builtins", "int", (parsed.get_item("amount")?,), None)?;
            let kwargs = PyDict::new(py);
            kwargs.set_item(key, bound)?;
            return Ok(Some(standard_predicate(py, &kwargs)?));
        }
    }
    if let Some(parsed) = match_text(
        py,
        r"non-(?P<subtype>[A-Za-z][A-Za-z '-]*) creatures",
        quality,
    )? {
        let kind = canonical_subtype(&parsed.get_item("subtype")?)?;
        if kind.is_none() {
            return Ok(None);
        }
        return Ok(Some(standard_predicate(
            py,
            &fields!(py, "types_all" => ("creature",), "excluded_subtypes" => (kind,)),
        )?));
    }
    if quality == "legendary creatures" {
        return Ok(Some(standard_predicate(
            py,
            &fields!(py, "types_all" => ("creature",), "supertypes_all" => ("legendary",)),
        )?));
    }
    let creature = match_text(py, r"(?P<subtype>[A-Za-z][A-Za-z '-]*) creatures", quality)?;
    let name = if let Some(row) = &creature {
        row.get_item("subtype")?
    } else {
        string(py, quality)
    };
    let kind = canonical_subtype(&name)?;
    if kind.is_none() {
        return Ok(None);
    }
    let kwargs = fields!(py, "subtypes_all" => (kind,));
    if creature.is_some() {
        kwargs.set_item("types_all", ("creature",))?;
    }
    Ok(Some(standard_predicate(py, &kwargs)?))
}

pub(super) fn quality_from_text<'py>(
    py: Python<'py>,
    quality: &str,
) -> PyResult<Option<Value<'py>>> {
    if quality == "everything" {
        return Ok(Some(protection_spec(py, "EVERYTHING", None, None)?));
    }
    for (vocabulary, variant) in [
        ("_COLOR_NAMES", "COLOR"),
        ("_CARD_TYPE_QUALITIES", "CARD_TYPE"),
        ("_SUBTYPE_QUALITIES", "SUBTYPE"),
    ] {
        let values = attr(py, MODEL, vocabulary)?;
        if values.contains(quality)? {
            return Ok(Some(protection_spec(
                py,
                variant,
                Some(values.get_item(quality)?),
                None,
            )?));
        }
    }
    predicate_from_text(py, quality)
}

#[pyclass]
pub(crate) struct ProtectionFragments;

#[pymethods]
impl ProtectionFragments {
    #[staticmethod]
    fn validate_source(value: &Value<'_>) -> PyResult<()> {
        validate_source(value)
    }

    #[staticmethod]
    fn source_to_dict<'py>(value: &Value<'py>) -> PyResult<Value<'py>> {
        source_to_dict(value)
    }
    #[staticmethod]
    fn source_from_dict<'py>(class: &Value<'py>, value: &Value<'py>) -> PyResult<Value<'py>> {
        source_from_dict(class, value)
    }
    #[staticmethod]
    fn validate_protection(spec: &Value<'_>) -> PyResult<()> {
        protection_validate(spec)
    }
    #[staticmethod]
    fn protection_to_dict<'py>(spec: &Value<'py>) -> PyResult<Value<'py>> {
        protection_to_dict(spec)
    }
    #[staticmethod]
    fn protection_from_dict<'py>(class: &Value<'py>, value: &Value<'py>) -> PyResult<Value<'py>> {
        from_quality_wire(class, value)
    }

    /// Split a fixed creature definition from one intrinsic color protection clause.
    #[staticmethod]
    fn parse_fixed_token_color_protection<'py>(
        py: Python<'py>,
        text: &str,
    ) -> PyResult<Option<(Value<'py>, Value<'py>)>> {
        let Some(found) = match_text(
            py,
            r"(?P<creation>Create [^.]+ creature tokens?) with protection from (?P<color>white|blue|black|red|green)\.?",
            text,
        )?
        else {
            return Ok(None);
        };
        let color: String = found
            .get_item("color")?
            .call_method0("casefold")?
            .extract()?;
        let Some(spec) = quality_from_text(py, &color)? else {
            return Ok(None);
        };
        Ok(Some((found.get_item("creation")?, spec)))
    }

    /// Fixed token definitions admit only the source-independent color form.
    #[staticmethod]
    fn is_fixed_token_color_protection(spec: &Value<'_>) -> PyResult<bool> {
        Ok(spec.getattr("schema_version")?.eq(1)?
            && spec
                .getattr("quality_kind")?
                .is(&quality_variant(spec.py(), "COLOR")?))
    }

    #[staticmethod]
    fn parse_protection_line<'py>(line: &Value<'py>) -> PyResult<Option<Value<'py>>> {
        let py = line.py();
        let chunks = call(py, "builtins", "str", (line,), None)?
            .call_method0("strip")?
            .call_method0("split")?;
        let normalized: String = string(py, " ").call_method1("join", (chunks,))?.extract()?;
        // CR 702.16a. Capture names before folding or splitting lists. Only
        // accept an explicit source-name qualifier with closed boundaries.
        if let Some(found) = match_text(
            py,
            r#"protection from sources named (?:"(?P<quoted>[^"\r\n]+)"|(?P<single>[\w'-]+))\.?"#,
            &normalized,
        )? {
            let original: String = line.extract()?;
            if original.trim() != normalized {
                return Ok(None);
            }
            let quoted = found.get_item("quoted")?;
            let name = if quoted.is_none() {
                found.get_item("single")?
            } else {
                quoted
            };
            if !name.eq(name.call_method0("strip")?)? || !truth(&name.call_method0("isprintable")?)?
            {
                return Ok(None);
            }
            let spec = protection_spec(py, "NAME", Some(name), None)?;
            return Ok(Some(tuple(py, &[spec])?));
        }
        let Some(found) = match_text(py, r"protection from (?P<quality>[^.;]+)\.?", &normalized)?
        else {
            return Ok(None);
        };
        let quality = found
            .get_item("quality")?
            .call_method0("casefold")?
            .call_method0("strip")?;
        let parts = call(
            py,
            "re",
            "split",
            (r",\s*(?:and\s+)?from\s+|\s+and from\s+", quality),
            None,
        )?;
        let mut specs = Vec::new();
        for word in parts.try_iter()? {
            let word: String = word?.call_method0("strip")?.extract()?;
            if word.is_empty() || word.contains(',') || word.contains(" and ") {
                return Ok(None);
            }
            if word == "each color" {
                for symbol in ["W", "U", "B", "R", "G"] {
                    specs.push(protection_spec(
                        py,
                        "COLOR",
                        Some(string(py, symbol)),
                        None,
                    )?);
                }
                continue;
            }
            let Some(spec) = quality_from_text(py, &word)? else {
                return Ok(None);
            };
            specs.push(spec);
        }
        if specs.is_empty() {
            Ok(None)
        } else {
            Ok(Some(tuple(py, &specs)?))
        }
    }
}

fn valid_text(value: &Value<'_>, exact: bool) -> bool {
    if exact {
        value.get_type().is(&value.py().get_type::<PyString>())
    } else {
        value.is_instance_of::<PyString>()
    }
}

fn supported_version(value: &Value<'_>, accepted: &[i64]) -> PyResult<bool> {
    if !value.get_type().is(&value.py().get_type::<PyInt>()) {
        return Ok(false);
    }
    for accepted in accepted {
        if value.eq(*accepted)? {
            return Ok(true);
        }
    }
    Ok(false)
}

fn source_to_dict<'py>(value: &Value<'py>) -> PyResult<Value<'py>> {
    let py = value.py();
    let class = attr(py, MODEL, "ProtectionSourcePredicateSpec")?;
    if value.get_type().as_any().is(&class) {
        let generated = call(
            py,
            MODEL,
            "_generated_wire",
            ("wire_protection_source_predicate_spec", value),
            None,
        )?;
        if !generated.is_none() {
            return Ok(generated);
        }
    }
    let result = PyDict::new(py);
    for field in SOURCE_FIELDS {
        let contents = value.getattr(*field)?;
        if *field == "maximum_mana_value" && contents.is_none() {
            continue;
        }
        if matches!(
            *field,
            "types_all" | "subtypes_all" | "excluded_subtypes" | "supertypes_all"
        ) {
            result.set_item(field, pyo3::types::PyList::new(py, values(&contents)?)?)?;
        } else {
            result.set_item(field, contents)?;
        }
    }
    Ok(result.into_any())
}

fn source_from_dict<'py>(class: &Value<'py>, value: &Value<'py>) -> PyResult<Value<'py>> {
    let py = value.py();
    if !map(value)? {
        return Err(error(
            py,
            "Protection source predicate fields are incomplete or unknown",
        ));
    }
    let has_max = value.contains("maximum_mana_value")?;
    let fields = if has_max {
        SOURCE_FIELDS
    } else {
        &SOURCE_FIELDS[..SOURCE_FIELDS.len() - 1]
    };
    if !exact_fields(value, fields)?
        || has_max
            && !get(value, "maximum_mana_value")?
                .get_type()
                .is(&py.get_type::<PyInt>())
    {
        return Err(error(
            py,
            "Protection source predicate fields are incomplete or unknown",
        ));
    }
    let kwargs = crate::python_scalar_bridge::dict_copy(value)?;
    class.call((), Some(&kwargs))
}

fn protection_validate(spec: &Value<'_>) -> PyResult<()> {
    let py = spec.py();
    let version = spec.getattr("schema_version")?;
    if !supported_version(&version, &[1, 2, 3, 4, 5, 6])? {
        return Err(error(py, "Unsupported protection fragment schema version"));
    }
    let kind = spec.getattr("quality_kind")?;
    if !kind.is_instance(&attr(py, MODEL, "ProtectionQualityKind")?)? {
        return Err(error(py, "Unsupported protection quality kind"));
    }
    call(
        py,
        "quorune.protection_attachment_exceptions",
        "validate_protection_attachment_exception",
        (spec,),
        None,
    )?;
    let quality = spec.getattr("quality")?;
    let predicate = spec.getattr("source_predicate")?;
    let key: String = kind.getattr("value")?.extract()?;
    if key == "name" {
        if !version.eq(6)?
            || !predicate.is_none()
            || !valid_text(&quality, true)
            || quality.len()? == 0
            || !quality.eq(quality.call_method0("strip")?)?
            || !truth(&quality.call_method0("isprintable")?)?
        {
            return Err(error(
                py,
                "Named protection requires an explicit card name and version 6",
            ));
        }
        return Ok(());
    }
    if key == "player" {
        if !version.eq(4)?
            || !predicate.is_none()
            || !valid_text(&quality, true)
            || quality.len()? == 0
            || truth(&quality.call_method1("startswith", ("$",))?)?
            || !quality.eq(quality.call_method0("strip")?)?
        {
            return Err(error(
                py,
                "Player protection requires its version and an exact bound seat",
            ));
        }
        return Ok(());
    }
    if key == "predicate" {
        if !version.eq(2)?
            || !quality.is_none()
            || !predicate.is_instance(&attr(py, MODEL, "ProtectionSourcePredicateSpec")?)?
        {
            return Err(error(
                py,
                "Protection predicates require schema version 2 and a typed source predicate",
            ));
        }
        return Ok(());
    }
    if !supported_version(&version, &[1, 3, 5])? || !predicate.is_none() {
        return Err(error(
            py,
            "Legacy Protection qualities require schema version 1",
        ));
    }
    if key == "everything" {
        if !quality.is_none() {
            return Err(error(
                py,
                "Protection from everything cannot carry a quality value",
            ));
        }
        return Ok(());
    }
    if !valid_text(&quality, false) || !truth(&quality.call_method0("strip")?)? {
        return Err(error(py, "A protection quality requires a nonempty value"));
    }
    let normalized = string(py, " ").call_method1("join", (quality.call_method0("split")?,))?;
    let normalized = if key == "color" {
        let upper = normalized.call_method0("upper")?;
        let color: String = upper.extract()?;
        if !matches!(color.as_str(), "W" | "U" | "B" | "R" | "G") {
            return Err(error(
                py,
                "Protection color qualities use Magic color symbols",
            ));
        }
        upper
    } else {
        let lower = normalized.call_method0("casefold")?;
        let legal = if key == "card_type" {
            attr(py, "quorune.type_subtype_vocabulary", "CARD_TYPES")?
        } else {
            attr(py, MODEL, "_SUBTYPE_QUALITIES")?.call_method0("values")?
        };
        if !legal.contains(&lower)? {
            return Err(error(
                py,
                &format!("Unsupported protection quality {}", quality.repr()?),
            ));
        }
        lower
    };
    set_attr(spec, "quality", &normalized)
}

fn protection_to_dict<'py>(owner: &Value<'py>) -> PyResult<Value<'py>> {
    let py = owner.py();
    let schema = owner.getattr("schema_version")?;
    let kwargs = fields!(py, "schema_version" => &schema, "quality_kind" => owner.getattr("quality_kind")?.getattr("value")?,
                         "quality" => owner.getattr("quality")?);
    if schema.eq(2)? {
        kwargs.set_item(
            "source_predicate",
            owner.getattr("source_predicate")?.call_method0("to_dict")?,
        )?;
    }
    if schema.eq(3)? {
        kwargs.set_item(
            "exempt_aura_incarnation",
            owner.getattr("exempt_aura_incarnation")?,
        )?;
    }
    if schema.eq(5)? {
        kwargs.set_item(
            "attachment_retention",
            owner
                .getattr("attachment_retention")?
                .call_method0("to_dict")?,
        )?;
    }
    Ok(kwargs.into_any())
}

fn from_quality_wire<'py>(class: &Value<'py>, value: &Value<'py>) -> PyResult<Value<'py>> {
    let py = value.py();
    let mut expected = vec!["schema_version", "quality_kind", "quality"];
    if !map(value)?
        || expected
            .iter()
            .any(|field| !value.contains(*field).unwrap_or(false))
    {
        return Err(error(
            py,
            "Protection fragments require schema_version, quality_kind, and quality",
        ));
    }
    let version = get(value, "schema_version")?;
    let raw_kind = get(value, "quality_kind")?;
    let quality = get(value, "quality")?;
    if !version.get_type().is(&py.get_type::<PyInt>()) {
        return Err(error(
            py,
            "Protection fragment schema_version must be an integer",
        ));
    }
    if !valid_text(&raw_kind, false) {
        return Err(error(
            py,
            "Protection fragment quality_kind must be a string",
        ));
    }
    if !quality.is_none() && !valid_text(&quality, false) {
        return Err(error(
            py,
            "Protection fragment quality must be a string or null",
        ));
    }
    let kind = attr(py, MODEL, "ProtectionQualityKind")?
        .call1((raw_kind,))
        .map_err(|cause| {
            if !cause.is_instance_of::<PyValueError>(py) {
                return cause;
            }
            let result = error(py, "Unsupported protection quality kind");
            result.set_cause(py, Some(cause));
            result
        })?;
    for (code, field) in [
        (2, "source_predicate"),
        (3, "exempt_aura_incarnation"),
        (5, "attachment_retention"),
    ] {
        if version.eq(code)? {
            expected.push(field);
        }
    }
    if !exact_fields(value, &expected)? {
        return Err(error(
            py,
            "Protection fragment fields are incomplete or unknown",
        ));
    }
    let kwargs =
        fields!(py, "schema_version" => &version, "quality_kind" => kind, "quality" => quality);
    if version.eq(2)? {
        kwargs.set_item(
            "source_predicate",
            attr(py, MODEL, "ProtectionSourcePredicateSpec")?
                .call_method1("from_dict", (get(value, "source_predicate")?,))?,
        )?;
    }
    if version.eq(3)? {
        kwargs.set_item(
            "exempt_aura_incarnation",
            get(value, "exempt_aura_incarnation")?,
        )?;
    }
    if version.eq(5)? {
        let retention = attr(
            py,
            "quorune.protection_attachment_exceptions",
            "ProtectionAttachmentRetention",
        )?
        .call_method1("from_dict", (get(value, "attachment_retention")?,))
        .map_err(|cause| {
            if !cause.is_instance_of::<PyValueError>(py) {
                return cause;
            }
            let displayed = cause.to_string();
            let source = cause.value(py).str();
            let result = error(
                py,
                source
                    .as_ref()
                    .ok()
                    .and_then(|s| s.to_str().ok())
                    .unwrap_or(&displayed),
            );
            result.set_cause(py, Some(cause));
            result
        })?;
        kwargs.set_item("attachment_retention", retention)?;
    }
    class.call((), Some(&kwargs))
}
