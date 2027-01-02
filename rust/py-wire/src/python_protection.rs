//! Protection source projection and DEBT adjudication through the canonical host.

use pyo3::exceptions::{PyTypeError, PyValueError};
use pyo3::prelude::*;
use pyo3::types::{PyFloat, PyFrozenSet, PyInt};

use np_python_bridge::python_scalar_bridge::{
    Value, attr, call, fields, get, sequence, string, truth, tuple, values,
};

const PROTECTION: &str = "quorune.protection";
const FRAGMENTS: &str = "quorune.ability_fragments";
const ALL_PROTECTION_COLORS: [&str; 5] = ["W", "U", "B", "R", "G"];

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
enum ThreeValuedVerdict {
    Allowed,
    Blocked,
    Unresolved,
}

fn combine_each_set_verdicts(
    verdicts: impl IntoIterator<Item = ThreeValuedVerdict>,
) -> ThreeValuedVerdict {
    let mut unresolved = false;
    for item in verdicts {
        match item {
            ThreeValuedVerdict::Blocked => return ThreeValuedVerdict::Blocked,
            ThreeValuedVerdict::Unresolved => unresolved = true,
            ThreeValuedVerdict::Allowed => {}
        }
    }
    if unresolved {
        ThreeValuedVerdict::Unresolved
    } else {
        ThreeValuedVerdict::Allowed
    }
}

fn expand_color_symbols(excluded: impl IntoIterator<Item = String>) -> Vec<&'static str> {
    let excluded_upper: std::collections::HashSet<String> = excluded
        .into_iter()
        .map(|c| c.to_ascii_uppercase())
        .collect();
    ALL_PROTECTION_COLORS
        .into_iter()
        .filter(|c| !excluded_upper.contains(*c))
        .collect()
}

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
    source_controller: Option<&Value<'py>>,
) -> PyResult<Value<'py>> {
    let py = value.py();
    let type_line = get(value, "type_line")?;
    let line_known = type_line.extract::<String>().is_ok();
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
        "mana_value" => mana_value, "color_facts_known" => value.contains("colors")? && all_colors_recognized,
        "card_types_known" => line_known || value.contains("card_types")? || value.contains("types")?,
        "subtypes_known" => line_known || value.contains("subtypes")?,
        "supertypes_known" => line_known || value.contains("supertypes")?,
        "name" => get(value, "name")?.extract::<String>().ok());
    if let Some(controller) = source_controller {
        kwargs.set_item("source_controller", controller)?;
    }
    class.call((), Some(&kwargs))
}

/// CR 702.16k. A stale controller field on an uncontrolled card cannot
/// displace its owner. Legacy effects with unknown zone retain their actor.
fn protection_player<'py>(source: &Value<'py>) -> PyResult<Value<'py>> {
    let zone: String = source.getattr("zone")?.extract()?;
    if matches!(zone.as_str(), "battlefield" | "stack" | "unknown") {
        let controller = source.getattr("controller")?;
        if truth(&controller)? {
            return Ok(controller);
        }
    }
    source.getattr("owner")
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
            let player = protection_player(&card)?;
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
    // A known mismatch disproves a conjunction even when another term is unknown.
    let mut unknown = false;
    for (required, available, known) in [
        ("types_all", "card_types", "card_types_known"),
        ("subtypes_all", "subtypes", "subtypes_known"),
        ("supertypes_all", "supertypes", "supertypes_known"),
    ] {
        let terms = spec.getattr(required)?;
        if !truth(&source.getattr(known)?)? {
            unknown |= truth(&terms)?;
        } else if !types_include(source, available, &terms)? {
            return verdict(py, "ALLOWED");
        }
    }
    let subtypes = source.getattr("subtypes")?;
    for excluded in spec.getattr("excluded_subtypes")?.try_iter()? {
        let excluded = excluded?;
        if !truth(&source.getattr("subtypes_known")?)? {
            unknown = true;
        } else if subtypes.contains(excluded)? {
            return verdict(py, "ALLOWED");
        }
    }
    let color_count = source.getattr("colors")?.len()?;
    let color_condition = spec.getattr("color_count")?;
    let zero_colors = color_condition.eq("colorless")?;
    if !color_condition.is_none() && !truth(&source.getattr("color_facts_known")?)? {
        unknown = true;
    } else if (zero_colors && color_count != 0)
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
    verdict(py, if unknown { "UNRESOLVED" } else { "BLOCKED" })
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
    let name_kind = all.getattr("NAME")?;
    let domains = [
        (all.getattr("COLOR")?, "colors", "color_facts_known"),
        (all.getattr("CARD_TYPE")?, "card_types", "card_types_known"),
        (all.getattr("SUBTYPE")?, "subtypes", "subtypes_known"),
    ];
    for spec in specs {
        let kind = spec.getattr("quality_kind")?;
        let term = spec.getattr("quality")?;
        if kind.is(&player_kind) {
            let controller = if source.is_none() {
                py.None().into_bound(py)
            } else {
                source.getattr("source_controller")?
            };
            if source_player.eq(&term)? || controller.eq(&term)? {
                return Ok(blocked);
            }
            unresolved |= source_player.is_none() && controller.is_none();
        } else if source.is_none() {
            unresolved = true;
        } else if kind.is(&predicate_kind) {
            let result = predicate_verdict(&spec.getattr("source_predicate")?, source)?;
            if result.is(&blocked) {
                return Ok(result);
            }
            unresolved |= result.is(&unknown);
        } else if kind.is(&name_kind) {
            let name = source.getattr("name")?;
            if name.is_none() {
                unresolved = true;
            } else if name
                .call_method0("casefold")?
                .eq(term.call_method0("casefold")?)?
            {
                return Ok(blocked);
            }
        } else if let Some((_, domain, known)) = domains.iter().find(|(k, _, _)| kind.is(k)) {
            if !truth(&source.getattr(*known)?)? {
                unresolved = true;
            } else if source.getattr(*domain)?.contains(&term)? {
                return Ok(blocked);
            }
        } else {
            unresolved = true;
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
        source_from_characteristics(class, value, None)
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
        // A legacy low-level source carries identity only. Omit unavailable
        // domains so the same projection handles live and last-known facts.
        let data = fields!(py, "mana_value" => damage.getattr("mana_value")?,
            "name" => damage.getattr("name")?);
        if truth(&damage.getattr("characteristics_known")?)? {
            for name in ["colors", "types", "subtypes", "supertypes"] {
                data.set_item(name, damage.getattr(name)?)?;
            }
        }
        let controller = protection_player(damage)?;
        let source = source_from_characteristics(
            &attr(py, PROTECTION, "ProtectionSource")?,
            data.as_any(),
            None,
        )?;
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
                // The activating player may differ from the source controller.
                Some(&controller),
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

    #[staticmethod]
    fn expand_protection_set<'py>(values_in: &Value<'py>) -> PyResult<Value<'py>> {
        let py = values_in.py();
        let spec_cls = attr(py, FRAGMENTS, "ProtectionSpec")?;
        let mut expanded: Vec<Value<'py>> = Vec::new();
        for item in values_in.try_iter()? {
            let item = item?;
            if !item.is_instance(&spec_cls)? {
                let name: String = item.get_type().name()?.extract()?;
                return Err(PyTypeError::new_err(format!(
                    "Expected ProtectionSpec, got {name}"
                )));
            }
            let mut duplicate = false;
            for existing in &expanded {
                if existing.eq(&item)? {
                    duplicate = true;
                    break;
                }
            }
            if !duplicate {
                expanded.push(item);
            }
        }
        tuple(py, &expanded)
    }

    #[staticmethod]
    #[pyo3(signature = (excluded=None))]
    fn protection_from_each_color_specs<'py>(
        py: Python<'py>,
        excluded: Option<&Value<'py>>,
    ) -> PyResult<Value<'py>> {
        let mut excluded_terms = Vec::new();
        if let Some(excluded) = excluded {
            for color in excluded.try_iter()? {
                let term: String = call(py, "builtins", "str", (color?,), None)?.extract()?;
                excluded_terms.push(term);
            }
        }
        let spec_cls = attr(py, FRAGMENTS, "ProtectionSpec")?;
        let color_kind = attr(py, FRAGMENTS, "ProtectionQualityKind")?.getattr("COLOR")?;
        let mut specs = Vec::new();
        for symbol in expand_color_symbols(excluded_terms) {
            specs.push(spec_cls.call1((&color_kind, symbol))?);
        }
        tuple(py, &specs)
    }

    #[staticmethod]
    fn protection_from_each_player_specs<'py>(seats: &Value<'py>) -> PyResult<Value<'py>> {
        let py = seats.py();
        let spec_cls = attr(py, FRAGMENTS, "ProtectionSpec")?;
        let player_kind = attr(py, FRAGMENTS, "ProtectionQualityKind")?.getattr("PLAYER")?;
        let kwargs = fields!(py, "schema_version" => 4);
        let mut raw = Vec::new();
        for seat in seats.try_iter()? {
            raw.push(spec_cls.call((&player_kind, seat?), Some(&kwargs))?);
        }
        let raw_tuple = tuple(py, &raw)?;
        Self::expand_protection_set(&raw_tuple)
    }

    #[staticmethod]
    #[pyo3(signature = (specs, source, aura=None, attachment=None, simultaneous=None, source_player=None))]
    fn protection_from_each_verdict<'py>(
        specs: &Value<'py>,
        source: &Value<'py>,
        aura: Option<&Value<'py>>,
        attachment: Option<&Value<'py>>,
        simultaneous: Option<&Value<'py>>,
        source_player: Option<&Value<'py>>,
    ) -> PyResult<Value<'py>> {
        let py = specs.py();
        let expanded = Self::expand_protection_set(specs)?;
        let none = py.None().into_bound(py);
        let empty_tuple = tuple(py, &[])?;
        let aura = aura.unwrap_or(&none);
        let attachment = attachment.unwrap_or(&none);
        let simultaneous = simultaneous.unwrap_or(&empty_tuple);
        let source_player = source_player.unwrap_or(&none);
        let blocked = verdict(py, "BLOCKED")?;
        let unknown = verdict(py, "UNRESOLVED")?;
        let writer = attr(py, FRAGMENTS, "ability_fragment_to_dict")?;
        let mut outcomes = Vec::new();
        for spec in expanded.try_iter()? {
            let spec = spec?;
            let fragment = writer.call1((&spec,))?;
            let single = fields!(
                py,
                "keywords" => vec!["Protection"],
                "ability_fragments" => vec![fragment]
            );
            let item = evaluate(
                single.as_any(),
                source,
                aura,
                attachment,
                simultaneous,
                source_player,
            )?;
            let mapped = if item.is(&blocked) {
                ThreeValuedVerdict::Blocked
            } else if item.is(&unknown) {
                ThreeValuedVerdict::Unresolved
            } else {
                ThreeValuedVerdict::Allowed
            };
            outcomes.push(mapped);
            if mapped == ThreeValuedVerdict::Blocked {
                break;
            }
        }
        let final_name = match combine_each_set_verdicts(outcomes) {
            ThreeValuedVerdict::Blocked => "BLOCKED",
            ThreeValuedVerdict::Unresolved => "UNRESOLVED",
            ThreeValuedVerdict::Allowed => "ALLOWED",
        };
        verdict(py, final_name)
    }
}

#[cfg(test)]
mod tests {
    use super::{
        ALL_PROTECTION_COLORS, ThreeValuedVerdict, combine_each_set_verdicts, expand_color_symbols,
    };

    #[test]
    fn color_expansion_handles_full_complement_case_and_duplicates() {
        assert_eq!(
            expand_color_symbols(Vec::<String>::new()),
            ALL_PROTECTION_COLORS
        );
        assert_eq!(
            expand_color_symbols(vec!["w".into(), "R".into(), "W".into()]),
            vec!["U", "B", "G"]
        );
        assert!(
            expand_color_symbols(vec![
                "W".into(),
                "U".into(),
                "B".into(),
                "R".into(),
                "G".into()
            ])
            .is_empty()
        );
    }

    #[test]
    fn kleene_three_valued_or_matches_cr_702_16i() {
        assert_eq!(combine_each_set_verdicts([]), ThreeValuedVerdict::Allowed);
        assert_eq!(
            combine_each_set_verdicts([ThreeValuedVerdict::Allowed, ThreeValuedVerdict::Allowed]),
            ThreeValuedVerdict::Allowed
        );
        assert_eq!(
            combine_each_set_verdicts([
                ThreeValuedVerdict::Allowed,
                ThreeValuedVerdict::Unresolved
            ]),
            ThreeValuedVerdict::Unresolved
        );
        assert_eq!(
            combine_each_set_verdicts([
                ThreeValuedVerdict::Unresolved,
                ThreeValuedVerdict::Blocked
            ]),
            ThreeValuedVerdict::Blocked
        );
        assert_eq!(
            combine_each_set_verdicts([
                ThreeValuedVerdict::Blocked,
                ThreeValuedVerdict::Unresolved
            ]),
            ThreeValuedVerdict::Blocked
        );
    }
}
