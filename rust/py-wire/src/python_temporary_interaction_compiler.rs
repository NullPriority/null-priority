//! Lower closed temporary target grammars through the existing typed owners.

use std::collections::HashSet;

use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use pyo3::types::{PyDict, PyList, PyString};

use np_python_bridge::python_recursion::RecursiveCall;
use np_python_bridge::python_scalar_bridge::{
    Optional, Value, attr, call, dict_copy, fields, map, optional, sequence, string, truth, tuple,
    values,
};

const COMPILER: &str = "quorune.compiler.temporary_target_interactions";
const MODEL: &str = "quorune.rules.temporary_target_interactions";
const FRAGMENTS: &str = "quorune.ability_fragments";
const QUERY: &str = "quorune.object_predicate";
const REGEX: &str = "quorune.compiler.regex_working_set";
const FIXED: &str = "quorune.compiler.fixed_target_effect_sequences";
const DIRECT: &str = "quorune.compiler.direct_target";
const TEMP: &str = "temporary-target-interaction";
const TARGETING: &str = "cr-115-targets";
const CONTINUOUS: &str = "cr-611-continuous-effects";
const PROTECTION: &[&str] = &[TEMP, TARGETING, CONTINUOUS, "protection"];

fn text_terms<'py>(py: Python<'py>, words: &[&str]) -> Vec<Value<'py>> {
    words.iter().map(|word| string(py, word)).collect()
}

fn full<'py>(py: Python<'py>, pattern: &str, text: &str) -> Optional<'py> {
    Ok(optional(call(
        py,
        REGEX,
        "fullmatch",
        (pattern, text, attr(py, REGEX, "IGNORECASE")?),
        None,
    )?))
}

fn normalized<'py>(py: Python<'py>, value: &Value<'py>, fold: bool) -> PyResult<String> {
    let value = if fold {
        value.call_method0("casefold")?
    } else {
        value.clone()
    };
    string(py, " ")
        .call_method1("join", (value.call_method0("split")?,))?
        .extract()
}

fn material(py: Python<'_>, raw: &str) -> PyResult<String> {
    let raw = normalized(py, &string(py, raw), false)?;
    let stripped = call(
        py,
        REGEX,
        "sub",
        (r"\s*\([^()]*(?:\([^()]*\)[^()]*)*\)\s*$", "", raw),
        None,
    )?;
    stripped.call_method0("strip")?.extract()
}

fn subject_schema<'py>(py: Python<'py>, subject: &Value<'py>) -> Optional<'py> {
    let target = call(py, DIRECT, "direct_permanent_target_spec", (subject,), None)?;
    if target.is_none() {
        Ok(None)
    } else {
        Ok(Some(target.call_method0("to_target_schema")?))
    }
}

fn simple_target<'py>(py: Python<'py>, relation: &str) -> PyResult<Value<'py>> {
    let fields = fields!(py, "zones" => PyList::new(py, ["battlefield"])?, "categories" => PyList::new(py, ["permanent"])?,
        "types_any" => PyList::new(py, ["creature"])?, "count" => 1);
    if relation != "any" {
        fields.set_item("controller_relation", relation)?;
    }
    Ok(fields.into_any())
}

fn make_template<'py>(
    schema: &Value<'py>,
    effects: &[Value<'py>],
    mechanics: &[Value<'py>],
) -> PyResult<Value<'py>> {
    let py = schema.py();
    let kwargs = fields!(py, "_effects" => tuple(py, effects)?, "_target_schema" => schema, "_mechanics" => tuple(py, mechanics)?);
    call(
        py,
        COMPILER,
        "TemporaryTargetInteractionTemplate",
        (),
        Some(&kwargs),
    )
}

fn plain_keywords<'py>(
    py: Python<'py>,
    text: &str,
    existing: bool,
    extended: bool,
) -> Optional<'py> {
    let kwargs = fields!(py, "existing_target" => existing, "extended" => extended);
    Ok(optional(call(
        py,
        FIXED,
        "fixed_target_characteristics_effect_template",
        (text,),
        Some(&kwargs),
    )?))
}

fn unique_mechanics<'py>(py: Python<'py>, values: Vec<Value<'py>>) -> PyResult<Vec<Value<'py>>> {
    let mut seen = HashSet::new();
    let mut result = Vec::new();
    for value in values {
        if seen.insert(value.extract::<String>()?) {
            result.push(value);
        }
    }
    let _ = py;
    Ok(result)
}

fn serialized_protection<'py>(py: Python<'py>, quality: &str) -> Optional<'py> {
    let fragments = call(
        py,
        FRAGMENTS,
        "parse_protection_line",
        (format!("Protection from {quality}"),),
        None,
    )?;
    if fragments.is_none() || fragments.len()? != 1 {
        return Ok(None);
    }
    Ok(Some(call(
        py,
        FRAGMENTS,
        "ability_fragment_to_dict",
        (fragments.get_item(0)?,),
        None,
    )?))
}

fn protect<'py>(py: Python<'py>, text: &str) -> Optional<'py> {
    let Some(matched) = full(
        py,
        r"(?P<subject>(?:another )?target .+?) gains protection from (?P<quality>.+?) until end of turn\.?",
        text,
    )?
    else {
        return Ok(None);
    };
    let Some(schema) = subject_schema(py, &matched.get_item("subject")?)? else {
        return Ok(None);
    };
    let quality: String = matched.get_item("quality")?.extract()?;
    let Some(fragment) = serialized_protection(py, &quality)? else {
        return Ok(None);
    };
    let grant = fields!(py, "op" => "grant_keyword_until_end_of_turn", "card" => "$target.0", "keyword" => "Protection", "ability_fragment" => fragment);
    Ok(Some(make_template(
        &schema,
        &[grant.into_any()],
        &text_terms(py, PROTECTION),
    )?))
}

fn own_other_creature<'py>(py: Python<'py>) -> PyResult<Value<'py>> {
    subject_schema(py, &string(py, "another target creature you control"))?
        .ok_or_else(|| PyValueError::new_err("Missing closed another-creature target schema"))
}

fn current_color_grants<'py>(py: Python<'py>, text: &str) -> Optional<'py> {
    let exact = concat!(
        "choose a color. another target creature you control gains toxic 1 and hexproof from that color ",
        "until end of turn. it can't be blocked by creatures of that color this turn."
    );
    if !string(py, text).call_method0("casefold")?.eq(exact)? {
        return Ok(None);
    }
    let effect = call(py, MODEL, "chosen_color_target_grant_effect", (), None)?;
    let mechanics = text_terms(
        py,
        &[
            TEMP,
            "chosen-color-temporary-target-grants",
            TARGETING,
            CONTINUOUS,
            "cr-509-declare-blockers-step",
        ],
    );
    Ok(Some(make_template(
        &own_other_creature(py)?,
        &[effect],
        &mechanics,
    )?))
}

fn typed_protection<'py>(py: Python<'py>, text: &str) -> Optional<'py> {
    const BODY: &str = "Another target creature you control gains protection from ";
    const END: &str = r" until end of turn[.]?";
    let colorless = full(
        py,
        &format!("{BODY}colorless or (?:from )?the color of your choice{END}"),
        text,
    )?
    .is_some();
    let card_type = !colorless
        && (full(
            py,
            &format!("{BODY}(?:a|the) card type of your choice{END}"),
            text,
        )?
        .is_some()
            || full(
                py,
                &format!(r"Choose a card type[.] {BODY}that type{END}"),
                text,
            )?
            .is_some());
    if !colorless && !card_type {
        return Ok(None);
    }
    let builder = if colorless {
        "chosen_color_or_colorless_target_protection_effect"
    } else {
        "chosen_card_type_target_protection_effect"
    };
    let effect = call(py, MODEL, builder, (), None)?;
    Ok(Some(make_template(
        &own_other_creature(py)?,
        &[effect],
        &text_terms(py, PROTECTION),
    )?))
}

fn signed_land_count<'py>(py: Python<'py>, text: &str) -> Optional<'py> {
    let Some(matched) = full(
        py,
        concat!(
            r"Target creature gets \+X/\+X or [-−]X/[-−]X until end of turn, where X is the number of ",
            r"(?P<lands>Plains|Islands|Swamps|Mountains|Forests) you control\.?"
        ),
        text,
    )?
    else {
        return Ok(None);
    };
    let plural: String = matched
        .get_item("lands")?
        .call_method0("casefold")?
        .extract()?;
    let kind = if plural == "plains" {
        "plains"
    } else {
        plural.strip_suffix('s').unwrap_or(&plural)
    };
    let effect = call(py, MODEL, "land_count_sign_effect", (kind,), None)?;
    Ok(Some(make_template(
        &simple_target(py, "any")?,
        &[effect],
        &text_terms(
            py,
            &[
                TEMP,
                "chosen-land-count-target-modifier",
                TARGETING,
                CONTINUOUS,
            ],
        ),
    )?))
}

fn color_only<'py>(py: Python<'py>, text: &str) -> Optional<'py> {
    let Some(matched) = full(
        py,
        concat!(
            r"(?P<subject>(?:another )?target .+?) gains protection ",
            r"from the color of (?P<chooser>your|its controller's) choice until end of turn\.?"
        ),
        text,
    )?
    else {
        return Ok(None);
    };
    let Some(schema) = subject_schema(py, &matched.get_item("subject")?)? else {
        return Ok(None);
    };
    let options = PyList::empty(py);
    let branches = PyDict::new(py);
    for (word, symbol) in [
        ("White", "W"),
        ("Blue", "U"),
        ("Black", "B"),
        ("Red", "R"),
        ("Green", "G"),
    ] {
        let Some(fragment) = serialized_protection(py, word)? else {
            return Ok(None);
        };
        options.append(fields!(py, "id" => symbol, "label" => word))?;
        let grant = fields!(py, "op" => "grant_keyword_until_end_of_turn", "card" => "$target.0", "keyword" => "Protection", "ability_fragment" => fragment);
        branches.set_item(symbol, PyList::new(py, [grant])?)?;
    }
    let chooser = if matched
        .get_item("chooser")?
        .call_method0("casefold")?
        .eq("your")?
    {
        "$controller"
    } else {
        "$target.current_controller.0"
    };
    let choice = fields!(py, "op" => "choose_option", "player" => chooser,
        "prompt" => "Choose a protection color.", "options" => options, "then_by_choice" => branches);
    Ok(Some(make_template(
        &schema,
        &[choice.into_any()],
        &text_terms(py, PROTECTION),
    )?))
}

fn choose_keywords<'py>(py: Python<'py>, text: &str) -> Optional<'py> {
    let Some(matched) = full(
        py,
        concat!(
            r"(?P<subject>target creature(?: you control)?) ",
            r"(?:(?P<stats>gets [+-]\d+/[+-]\d+) and )?gains your choice of ",
            r"(?P<first>[a-z ]+) or (?P<second>[a-z ]+) until end of turn\.?"
        ),
        text,
    )?
    else {
        return Ok(None);
    };
    let subject: String = matched.get_item("subject")?.extract()?;
    let normalized = normalized(py, &string(py, &subject), true)?;
    let relation = match normalized.as_str() {
        "target creature" => "any",
        "target creature you control" => "you",
        _ => return Ok(None),
    };
    let mut mechanics = text_terms(py, &[TEMP, TARGETING, CONTINUOUS]);
    let options = PyList::empty(py);
    let branches = PyDict::new(py);
    for group in ["first", "second"] {
        let word: String = matched.get_item(group)?.extract()?;
        let Some(parsed) = plain_keywords(
            py,
            &format!("It gains {word} until end of turn."),
            true,
            false,
        )?
        else {
            return Ok(None);
        };
        let keywords = parsed.getattr("keywords")?;
        if keywords.len()? != 1 {
            return Ok(None);
        }
        let label = keywords.get_item(0)?;
        if branches.contains(&label)? {
            return Ok(None);
        }
        options.append(fields!(py, "id" => &label, "label" => &label))?;
        branches.set_item(
            label,
            PyList::new(py, values(&parsed.getattr("effects")?)?)?,
        )?;
        mechanics.extend(values(&parsed.call_method0("compiled")?.get_item(3)?)?);
    }
    let mut effects = Vec::new();
    if let Some(stats) = optional(matched.get_item("stats")?) {
        let text = format!("{subject} {} until end of turn.", stats.str()?);
        if let Some(base) = plain_keywords(py, &text, false, false)? {
            effects.extend(values(&base.getattr("effects")?)?);
        }
    }
    effects.push(fields!(py, "op" => "choose_option", "player" => "$controller", "prompt" => "Choose a temporary keyword.",
        "options" => options, "then_by_choice" => branches).into_any());
    Ok(Some(make_template(
        &simple_target(py, relation)?,
        &effects,
        &unique_mechanics(py, mechanics)?,
    )?))
}

fn condition<'py>(py: Python<'py>, raw: &Value<'py>) -> Optional<'py> {
    let mut normalized = normalized(py, raw, true)?;
    normalized = call(
        py,
        REGEX,
        "sub",
        (r"^that creature\b", "it", normalized),
        None,
    )?
    .extract::<String>()?
    .replace('’', "'");
    normalized = call(py, REGEX, "sub", (r"^it is\b", "it's", normalized), None)?.extract()?;
    let mut queries = Vec::new();
    let make = |kwargs: &Bound<'py, PyDict>| call(py, QUERY, "ObjectQuerySpec", (), Some(kwargs));
    if normalized == "it has a counter on it" {
        return Ok(Some(call(
            py,
            MODEL,
            "TargetConditionSpec",
            (),
            Some(&fields!(py, "has_any_counter" => true)),
        )?));
    }
    let query = match normalized.as_str() {
        "it's legendary" | "it is legendary" => {
            fields!(py, "zones" => ("battlefield",), "supertypes_all" => ("legendary",))
        }
        "it's an artifact creature" => {
            fields!(py, "zones" => ("battlefield",), "types_all" => ("artifact", "creature"))
        }
        "it's a creature" => fields!(py, "zones" => ("battlefield",), "types_all" => ("creature",)),
        "it's a token" => fields!(py, "zones" => ("battlefield",), "token" => true),
        "it's a goblin or orc" => {
            fields!(py, "zones" => ("battlefield",), "subtypes_any" => ("goblin", "orc"))
        }
        "it's a vampire" => {
            fields!(py, "zones" => ("battlefield",), "subtypes_any" => ("vampire",))
        }
        "it's a spirit" => fields!(py, "zones" => ("battlefield",), "subtypes_any" => ("spirit",)),
        "it's an enchanted creature or enchantment creature" => {
            let state = call(
                py,
                QUERY,
                "PermanentStatePredicateSpec",
                (),
                Some(&fields!(py, "enchanted" => true)),
            )?;
            queries.push(make(
                &fields!(py, "zones" => ("battlefield",), "state_predicate" => state),
            )?);
            fields!(py, "zones" => ("battlefield",), "types_all" => ("creature", "enchantment"))
        }
        _ => {
            let Some(matched) = full(py, r"it's an? (?P<types>.+)", &normalized)? else {
                return Ok(None);
            };
            let terms: String = matched.get_item("types")?.extract()?;
            let mut subtypes = Vec::new();
            let canonical = attr(
                py,
                "quorune.creature_subtypes",
                "canonical_creature_subtype",
            )?;
            for word in terms.split(" or ") {
                let value = canonical.call1((word,))?;
                if value.is_none() || subtypes.len() >= 2 {
                    return Ok(None);
                }
                subtypes.push(value);
            }
            fields!(py, "zones" => ("battlefield",), "subtypes_any" => tuple(py, &subtypes)?)
        }
    };
    queries.push(make(&query)?);
    Ok(Some(call(
        py,
        MODEL,
        "TargetConditionSpec",
        (),
        Some(&fields!(py, "queries_any" => tuple(py, &queries)?)),
    )?))
}

fn with_condition<'py>(effects: &Value<'py>, condition: &Value<'py>) -> PyResult<Vec<Value<'py>>> {
    let mut result = Vec::new();
    for effect in effects.try_iter()? {
        let current = dict_copy(&effect?)?;
        current.set_item("target_condition", condition.call_method0("to_dict")?)?;
        result.push(current.into_any());
    }
    Ok(result)
}

fn linked_stats<'py>(py: Python<'py>, text: &str) -> Optional<'py> {
    let legacy = full(
        py,
        concat!(
            r"If that creature is an? (?P<subtype>.+?), it (?:also )?gets ",
            r"(?P<stats>[+-]\d+/[+-]\d+) until end of turn\."
        ),
        text,
    )?;
    let Some(matched) = full(
        py,
        concat!(
            r"If (?P<condition>.+?), (?:it|that creature) (?:also )?",
            r"(?P<result>(?:gets|gains) .+?) until end of turn\."
        ),
        text,
    )?
    else {
        return Ok(None);
    };
    let Some(condition) = condition(py, &matched.get_item("condition")?)? else {
        return Ok(None);
    };
    let suffix: String = matched.get_item("result")?.extract()?;
    let Some(result) = plain_keywords(
        py,
        &format!("Target creature {suffix} until end of turn."),
        false,
        false,
    )?
    else {
        return Ok(None);
    };
    let compiled = result.call_method0("compiled")?;
    let legacy = if let Some(legacy) = legacy {
        !call(
            py,
            "quorune.creature_subtypes",
            "canonical_creature_subtype",
            (legacy.get_item("subtype")?,),
            None,
        )?
        .is_none()
    } else {
        false
    };
    let name = if legacy {
        "linked-creature-subtype-stats-v1"
    } else {
        "linked-current-target-characteristics-v1"
    };
    let mut mechanics = text_terms(py, &[TEMP]);
    mechanics.extend(values(&compiled.get_item(3)?)?);
    Ok(Some(tuple(
        py,
        &[
            string(py, name),
            tuple(py, &with_condition(&compiled.get_item(1)?, &condition)?)?,
            compiled.get_item(2)?,
            tuple(py, &mechanics)?,
        ],
    )?))
}

fn conditional<'py>(py: Python<'py>, text: &str) -> Optional<'py> {
    let Some(matched) = full(
        py,
        concat!(
            r"(?P<base>Target creature(?: you control)? gets [+-]\d+/[+-]\d+ ",
            r"until end of turn\.) If (?P<condition>.+?), (?:it|that creature) also gains (?P<keywords>.+?) until end of turn\.?"
        ),
        text,
    )?
    else {
        return Ok(None);
    };
    let base: String = matched.get_item("base")?.extract()?;
    let Some(base) = plain_keywords(py, &base, false, false)? else {
        return Ok(None);
    };
    let suffix: String = matched.get_item("keywords")?.extract()?;
    let Some(bonus) = plain_keywords(
        py,
        &format!("It gains {suffix} until end of turn."),
        true,
        false,
    )?
    else {
        return Ok(None);
    };
    let Some(condition) = condition(py, &matched.get_item("condition")?)? else {
        return Ok(None);
    };
    let base = base.call_method0("compiled")?;
    let bonus = bonus.call_method0("compiled")?;
    let mut effects = values(&base.get_item(1)?)?;
    effects.extend(with_condition(&bonus.get_item(1)?, &condition)?);
    let mut mechanics = text_terms(py, &[TEMP]);
    mechanics.extend(values(&base.get_item(3)?)?);
    mechanics.extend(values(&bonus.get_item(3)?)?);
    Ok(Some(make_template(
        &base.get_item(2)?,
        &effects,
        &unique_mechanics(py, mechanics)?,
    )?))
}

fn expanded<'py>(py: Python<'py>, text: &str) -> Optional<'py> {
    if plain_keywords(py, text, false, false)?.is_some() {
        return Ok(None);
    }
    let Some(parsed) = plain_keywords(py, text, false, true)? else {
        return Ok(None);
    };
    if parsed.getattr("target_schema")?.is_none() {
        return Ok(None);
    }
    let parsed = parsed.call_method0("compiled")?;
    let mut mechanics = text_terms(py, &[TEMP]);
    mechanics.extend(values(&parsed.get_item(3)?)?);
    Ok(Some(make_template(
        &parsed.get_item(2)?,
        &values(&parsed.get_item(1)?)?,
        &mechanics,
    )?))
}

fn declaration_or_regen<'py>(py: Python<'py>, text: &str) -> Optional<'py> {
    let patterns = [
        (
            concat!(
                r"(?P<base>(?:Another )?Target creature(?: .+?)? (?:gets .+?|gains .+?) ",
                r"until end of turn) and can't be blocked this turn\.?"
            ),
            true,
        ),
        (
            concat!(
                r"(?P<base>Target creature(?: you control)? (?:gets .+?|gains .+?) ",
                r"until end of turn)\. Regenerate it\.?"
            ),
            false,
        ),
    ];
    for (pattern, blocks) in patterns {
        let Some(matched) = full(py, pattern, text)? else {
            continue;
        };
        let base: String = matched.get_item("base")?.extract()?;
        let Some(parsed) = plain_keywords(py, &(base + "."), false, false)? else {
            return Ok(None);
        };
        let parsed = parsed.call_method0("compiled")?;
        let mut effects = values(&parsed.get_item(1)?)?;
        let mut mechanics = text_terms(py, &[TEMP]);
        mechanics.extend(values(&parsed.get_item(3)?)?);
        let tail = if blocks {
            let added = call(
                py,
                "quorune.rules.temporary_declaration_restrictions",
                "temporary_declaration_restriction",
                ("unblockable",),
                None,
            )?;
            mechanics.extend(values(&added.getattr("mechanics")?)?);
            fields!(py, "op" => "grant_declaration_restriction_until_end_of_turn", "card" => "$target.0", "restriction" => "unblockable")
        } else {
            mechanics.push(string(py, "regenerate"));
            fields!(py, "op" => "regenerate", "card" => "$target.0")
        };
        effects.push(tail.into_any());
        return Ok(Some(make_template(
            &parsed.get_item(2)?,
            &effects,
            &unique_mechanics(py, mechanics)?,
        )?));
    }
    Ok(None)
}

fn uses_cost_x(value: &Value<'_>) -> PyResult<bool> {
    let _guard = RecursiveCall::enter(value.py(), c" while finding an announced temporary X")?;
    if value.is_instance_of::<PyString>() {
        return Ok(value.eq("$x")? || value.eq("$neg_x")?);
    }
    let children = if map(value)? {
        value.call_method0("values")?
    } else if sequence(value) {
        value.clone()
    } else {
        return Ok(false);
    };
    for child in children.try_iter()? {
        if uses_cost_x(&child?)? {
            return Ok(true);
        }
    }
    Ok(false)
}

fn decline_template<'py>(
    node: &Value<'py>,
    residuals: &Value<'py>,
    reason: &str,
    code: &str,
    blockers: &str,
) -> PyResult<Value<'py>> {
    let py = node.py();
    let kwargs = fields!(py, "kind" => code, "text" => node.getattr("text")?, "span" => node.getattr("span")?,
                         "reason" => reason, "blockers" => (blockers,));
    let residual = call(
        py,
        "quorune.compiler.ir_model",
        "append_residual",
        (residuals,),
        Some(&kwargs),
    )?;
    let mut ids = values(&node.getattr("residual_ids")?)?;
    ids.push(residual);
    let changes =
        fields!(py, "lowerable" => false, "exact" => false, "residual_ids" => tuple(py, &ids)?);
    call(py, "dataclasses", "replace", (node,), Some(&changes))
}

#[pyclass]
pub(crate) struct TemporaryInteractionCompiler;

#[pymethods]
impl TemporaryInteractionCompiler {
    #[staticmethod]
    fn optional_entry_group(py: Python<'_>, text: &str) -> PyResult<Option<String>> {
        let Some(matched) = full(
            py,
            r"You may have (([A-Za-z]+) creatures you control (?:gain [A-Za-z]+(?: [A-Za-z]+)?|get [+-][0-9]+/[+-][0-9]+) until end of turn\.)",
            text,
        )?
        else {
            return Ok(None);
        };
        let subtype = call(
            py,
            "quorune.creature_subtypes",
            "canonical_creature_subtype",
            (matched.get_item(2)?,),
            None,
        )?;
        if subtype.is_none() {
            return Ok(None);
        }
        Ok(Some(matched.get_item(1)?.extract()?))
    }

    #[staticmethod]
    fn other_creature_stats<'py>(py: Python<'py>, text: &str, entry: bool) -> Optional<'py> {
        let pattern = if entry {
            r"other (?:([A-Za-z]+) )?creatures get ([+-][0-9]+)/([+-][0-9]+) until end of turn\.?"
        } else {
            r"All other creatures get ([+-][0-9]+)/([+-][0-9]+) until end of turn\.?"
        };
        let Some(matched) = full(py, pattern, text.trim())? else {
            return Ok(None);
        };
        let mut subtype = py.None().into_bound(py);
        if entry && !matched.get_item(1)?.is_none() {
            subtype = call(
                py,
                "quorune.creature_subtypes",
                "canonical_creature_subtype",
                (matched.get_item(1)?,),
                None,
            )?;
            if subtype.is_none() {
                return Ok(None);
            }
        }
        let index = 1 + usize::from(entry);
        let power = call(py, "builtins", "int", (matched.get_item(index)?,), None)?;
        let toughness = call(py, "builtins", "int", (matched.get_item(index + 1)?,), None)?;
        if !power.is_truthy()? && !toughness.is_truthy()? {
            return Ok(None);
        }
        Ok(Some(
            (subtype, power, toughness).into_pyobject(py)?.into_any(),
        ))
    }

    #[staticmethod]
    fn countered_creature_double_strike_text(text: &str) -> bool {
        text.split_whitespace()
            .collect::<Vec<_>>()
            .join(" ")
            .eq_ignore_ascii_case(
                "Creatures you control with counters on them gain double strike until end of turn.",
            )
    }

    #[staticmethod]
    fn controller_color_damage_protection_text(text: &str) -> bool {
        let normalized = text.split_whitespace().collect::<Vec<_>>().join(" ");
        normalized.eq_ignore_ascii_case(concat!(
            "You and permanents you control gain hexproof until end of turn. ",
            "Prevent all damage that black and/or red sources would deal to creatures you control this turn.",
        ))
    }

    #[staticmethod]
    fn controlled_treefolk_and_forests_indestructible_text(text: &str) -> bool {
        let normalized = text.split_whitespace().collect::<Vec<_>>().join(" ");
        normalized.eq_ignore_ascii_case("Treefolk and Forests you control gain indestructible")
    }

    #[staticmethod]
    fn is_indestructible_damage_counter_grant(text: &str) -> bool {
        text.eq_ignore_ascii_case(concat!(
            "Until end of turn, target creature you control gains indestructible and ",
            "\"Whenever this creature is dealt damage, put that many +1/+1 counters on it.\""
        ))
    }

    #[staticmethod]
    fn attached_stat_choice(material: &str) -> Option<((i16, i16), (i16, i16))> {
        fn signed(value: &str) -> Option<i16> {
            let digits = value.strip_prefix(['+', '-'])?;
            if !matches!(digits.len(), 1 | 2) || !digits.bytes().all(|byte| byte.is_ascii_digit()) {
                return None;
            }
            value.parse().ok()
        }
        fn pair(value: &str) -> Option<(i16, i16)> {
            let (power, toughness) = value.split_once('/')?;
            let result = (signed(power)?, signed(toughness)?);
            (result != (0, 0)).then_some(result)
        }
        let choices = material
            .strip_prefix("enchanted creature gets ")?
            .strip_suffix(" until end of turn.")?;
        let (first, second) = choices.split_once(" or ")?;
        let pair = (pair(first)?, pair(second)?);
        (pair.0 != pair.1).then_some(pair)
    }

    #[staticmethod]
    fn avatar_four_keyword_result_text(text: &str) -> bool {
        text.split_whitespace().collect::<Vec<_>>().join(" ").eq_ignore_ascii_case(concat!(
            "Until end of turn, target creature you control becomes an Avatar in addition to its other types ",
            "and gains flying, first strike, lifelink, and hexproof."
        ))
    }

    #[staticmethod]
    fn template_post_init(value: &Value<'_>) -> PyResult<()> {
        let py = value.py();
        if !truth(&value.getattr("_effects")?)? || !truth(&value.getattr("_mechanics")?)? {
            return Err(PyValueError::new_err(
                "Temporary target interaction is empty",
            ));
        }
        let set = attr(py, "builtins", "object")?.getattr("__setattr__")?;
        for field in ["_effects", "_target_schema"] {
            set.call1((
                value,
                field,
                call(py, "copy", "deepcopy", (value.getattr(field)?,), None)?,
            ))?;
        }
        Ok(())
    }
    #[staticmethod]
    fn template_compiled<'py>(value: &Value<'py>) -> PyResult<Value<'py>> {
        let py = value.py();
        tuple(
            py,
            &[
                string(py, "temporary-target-interaction-v1"),
                call(py, "copy", "deepcopy", (value.getattr("_effects")?,), None)?,
                call(
                    py,
                    "copy",
                    "deepcopy",
                    (value.getattr("_target_schema")?,),
                    None,
                )?,
                value.getattr("_mechanics")?,
            ],
        )
    }
    #[staticmethod]
    fn controlled_creature_cast_x_base_text(text: &str) -> bool {
        text.split_whitespace()
            .collect::<Vec<_>>()
            .join(" ")
            .eq_ignore_ascii_case(
                "Creatures you control have base power and toughness X/X until end of turn.",
            )
    }

    #[staticmethod]
    fn controlled_blue_artifact_addition_text(text: &str) -> bool {
        text.split_whitespace()
            .collect::<Vec<_>>()
            .join(" ")
            .eq_ignore_ascii_case(concat!(
                "Until end of turn, target creature you control becomes a blue artifact ",
                "in addition to its other colors and types."
            ))
    }

    #[staticmethod]
    fn linked_creature_subtype_stats_template<'py>(py: Python<'py>, text: &str) -> Optional<'py> {
        linked_stats(py, text)
    }
    #[staticmethod]
    fn fixed_protection_template<'py>(py: Python<'py>, text: &str) -> Optional<'py> {
        protect(py, text)
    }
    #[staticmethod]
    fn chosen_color_target_grants_template<'py>(py: Python<'py>, text: &str) -> Optional<'py> {
        current_color_grants(py, text)
    }
    #[staticmethod]
    fn temporary_target_interaction_effect_template<'py>(
        py: Python<'py>,
        text: &str,
    ) -> Optional<'py> {
        let text = material(py, text)?;
        for hook in [
            "_fixed_protection_template",
            "_chosen_color_target_grants_template",
        ] {
            if let Some(template) = optional(call(py, COMPILER, hook, (&text,), None)?) {
                return Ok(Some(template));
            }
        }
        let lowering: [for<'a> fn(Python<'a>, &str) -> Optional<'a>; 7] = [
            typed_protection,
            signed_land_count,
            color_only,
            choose_keywords,
            conditional,
            declaration_or_regen,
            expanded,
        ];
        for parser in lowering {
            if let Some(template) = parser(py, &text)? {
                return Ok(Some(template));
            }
        }
        Ok(None)
    }
    #[staticmethod]
    fn loyalty_counter_subtype_keyword_text(text: &str) -> bool {
        text.eq_ignore_ascii_case(concat!(
            "Put two +1/+1 counters on target creature. ",
            "It becomes an Angel in addition to its other types and gains flying."
        ))
    }

    #[staticmethod]
    fn loyalty_vampire_grant_counter_text(text: &str) -> bool {
        let normalized = text.replace('’', "'");
        normalized.eq_ignore_ascii_case(concat!(
            "Target creature you control gains deathtouch and lifelink until end of turn. ",
            "If it's a Vampire, put a +1/+1 counter on it."
        ))
    }

    #[staticmethod]
    fn restrict_context<'py>(
        record: &Value<'py>,
        face_id: &Value<'py>,
        nodes: &Value<'py>,
        residuals: &Value<'py>,
    ) -> PyResult<Value<'py>> {
        let py = record.py();
        let mut mana = record.getattr("mana_cost")?;
        let faces = record.getattr("faces")?;
        if truth(&faces)? {
            for face in faces.try_iter()? {
                let face = face?;
                let name = face.call_method1("get", ("name",))?;
                let name = if truth(&name)? {
                    call(py, "builtins", "str", (name,), None)?
                } else {
                    string(py, "")
                };
                if !name.eq(face_id)? {
                    continue;
                }
                let data = face.call_method1("get", ("mana_cost",))?;
                mana = if truth(&data)? {
                    call(py, "builtins", "str", (data,), None)?
                } else {
                    string(py, "")
                };
                break;
            }
        }
        let bind_x = mana.call_method0("upper")?.contains("{X}")?;
        let mut result = Vec::new();
        for node in nodes.try_iter()? {
            let mut node = node?;
            let effects = node.getattr("effects")?;
            let mut protected = false;
            let mut colorless = false;
            for effect in effects.try_iter()? {
                let effect = effect?;
                if effect.contains(crate::python_temporary_interactions::PROTECTION_FIELD)? {
                    protected = true;
                    colorless = np_python_bridge::python_scalar_bridge::get(
                        &effect,
                        crate::python_temporary_interactions::PROTECTION_FIELD,
                    )?
                    .eq(2)?;
                    break;
                }
            }
            if protected
                && (!node.getattr("kind")?.eq("activated_ability")?
                    || !node.getattr("active_zone")?.eq("battlefield")?
                    || !truth(&call(
                        py,
                        "quorune.compiler.activated_costs",
                        "plain_tap_activation_price_is_closed",
                        (node.getattr("cost")?,),
                        None,
                    )?)?)
            {
                let scope = if colorless {
                    "color or colorless"
                } else {
                    "card-type"
                };
                node = decline_template(
                    &node,
                    residuals,
                    &format!(
                        "Chosen {scope} protection requires its tap-only battlefield activation"
                    ),
                    "dependency_contract",
                    &format!("unsupported chosen {scope} protection price or source"),
                )?;
            }
            if node.getattr("mechanics")?.contains(TEMP)?
                && uses_cost_x(&effects)?
                && (!node.getattr("kind")?.eq("spell_ability")? || !bind_x)
                && !(node.getattr("kind")?.eq("activated_ability")?
                    && truth(&call(
                        py,
                        "quorune.rules.announced_subtype_sacrifice",
                        "is_announced_subtype_cost_schema",
                        (node.getattr("cost")?,),
                        None,
                    )?)?)
            {
                node = decline_template(
                    &node,
                    residuals,
                    "Temporary cost-X requires a spell mana cost that binds X",
                    "quantity_expression",
                    "unbound or unsupported temporary X quantity",
                )?;
            }
            result.push(node);
        }
        Ok(PyList::new(py, result)?.into_any())
    }
}
