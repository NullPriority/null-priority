//! Production lowering for exact targeted and simultaneous destruction grammars.

use std::collections::BTreeSet;

use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use pyo3::types::{PyBool, PyDict, PyList};

use crate::python_qualified_destruction::{
    SOURCE_EXCLUSION, nonland_nontoken_query, source_excluding_nonland_nontoken_set,
};
use np_python_bridge::python_scalar_bridge::{
    Optional, Value, attr, call, dict_copy, fields, get, optional, string, truth, tuple, values,
};

const COMPILER: &str = "quorune.compiler.destruction_templates";
const DIRECT: &str = "quorune.compiler.direct_target";
const QUERY: &str = "quorune.object_predicate";
const QUALIFIED: &str = "quorune.compiler.qualified_destruction_queries";
const TARGET_OWNER: &str = "quorune.rules.qualified_destruction";
const AFFECTED: &str = "quorune.affected_permanents";
const REGEX: &str = "quorune.compiler.regex_working_set";
const CREATURE_SUBTYPES: &str = "quorune.creature_subtypes";
const TYPES: &[&str] = &[
    "artifact",
    "battle",
    "creature",
    "enchantment",
    "land",
    "planeswalker",
];
const DESTRUCTION_TAGS: &[&str] = &["destroy", "destroy-fixed-set", "cr-115-targets"];

fn error(msg: &str) -> PyErr {
    PyValueError::new_err(msg.to_owned())
}
fn text_terms<'py>(py: Python<'py>, terms: &[&str]) -> PyResult<Value<'py>> {
    tuple(
        py,
        &terms
            .iter()
            .map(|term| string(py, term))
            .collect::<Vec<_>>(),
    )
}
fn normalize(py: Python<'_>, raw: &str, fold: bool) -> PyResult<String> {
    let value = string(py, raw);
    let value = if fold {
        value.call_method0("casefold")?
    } else {
        value
    };
    string(py, " ")
        .call_method1("join", (value.call_method0("split")?,))?
        .extract()
}
fn matches<'py>(py: Python<'py>, pattern: &str, source: &str, folded: bool) -> Optional<'py> {
    if folded {
        Ok(optional(call(
            py,
            REGEX,
            "fullmatch",
            (pattern, source, attr(py, REGEX, "I")?),
            None,
        )?))
    } else {
        Ok(optional(call(
            py,
            REGEX,
            "fullmatch",
            (pattern, source),
            None,
        )?))
    }
}
fn compile_query<'py>(kwargs: &Bound<'py, PyDict>, exclude: bool) -> PyResult<Value<'py>> {
    let py = kwargs.py();
    Ok((
        call(py, QUERY, "ObjectQuerySpec", (), Some(kwargs))?,
        exclude,
    )
        .into_pyobject(py)?
        .into_any())
}
fn controlled_schema<'py>(py: Python<'py>, opponent: bool) -> PyResult<Value<'py>> {
    Ok(fields!(py, "zones" => PyList::new(py, ["player"])?, "categories" => PyList::new(py, ["player"])?,
        "count" => 1, "player_relation" => if opponent { "opponent" } else { "any" }).into_any())
}
fn split_regen<'py>(py: Python<'py>, text: &str) -> PyResult<(String, String)> {
    let raw = normalize(py, text, false)?;
    let matched = matches(
        py,
        concat!(
            r"(?P<destruction>destroy .+?\.)\s+",
            r"(?P<subject>it|they|that creature|those creatures|a creature destroyed this way|",
            r"creatures destroyed this way) can(?:not|'t) be regenerated(?: this turn)?\.?"
        ),
        &raw,
        true,
    )?;
    if let Some(matched) = matched {
        Ok((
            matched.get_item("destruction")?.extract()?,
            matched
                .get_item("subject")?
                .call_method0("casefold")?
                .extract()?,
        ))
    } else {
        Ok((raw, String::new()))
    }
}
fn split_types(text: &str) -> Option<Vec<&str>> {
    let input: Vec<_> = text.split(',').map(str::trim).collect();
    let mut results = BTreeSet::new();
    for word in input {
        let term = word.strip_suffix('s')?;
        if !TYPES.contains(&term) || !results.insert(term) {
            return None;
        }
    }
    Some(results.into_iter().collect())
}
fn singular_subject(py: Python<'_>, text: &str) -> PyResult<Option<String>> {
    let prefix = if text.starts_with("other ") {
        "other "
    } else {
        ""
    };
    let rest = text
        .strip_prefix(prefix)
        .unwrap_or(text)
        .replace(", and ", ", ")
        .replace(" and ", ", ");
    let terms: Vec<_> = rest.split(", ").collect();
    if (2..=4).contains(&terms.len())
        && terms.iter().all(|word| TYPES.contains(word))
        && terms.iter().collect::<BTreeSet<_>>().len() == terms.len()
    {
        return Ok(Some(format!(
            "{prefix}{}",
            terms
                .iter()
                .map(|term| format!("{term}s"))
                .collect::<Vec<_>>()
                .join(", ")
        )));
    }
    let Some(matched) = matches(
        py,
        concat!(
            r"(?P<prefix>(?:other )?(?:[a-z]+ )?)",
            r"(?P<kind>artifact|battle|creature|enchantment|land|permanent|planeswalker)(?P<tail> with flying| without flying)?"
        ),
        text,
        false,
    )?
    else {
        return Ok(None);
    };
    let tail = matched.get_item("tail")?;
    Ok(Some(format!(
        "{}{}s{}",
        matched.get_item("prefix")?.str()?,
        matched.get_item("kind")?.str()?,
        if tail.is_none() {
            String::new()
        } else {
            tail.extract()?
        }
    )))
}

fn fixed_query<'py>(py: Python<'py>, phrase: &str, singular: bool) -> Optional<'py> {
    let phrase = normalize(py, phrase, true)?;
    if singular {
        if let Some(found) = fixed_query(py, &phrase, false)? {
            return Ok(Some(found));
        }
        return match singular_subject(py, &phrase)? {
            Some(words) => fixed_query(py, &words, false),
            None => Ok(None),
        };
    }
    let (exclude, phrase) = phrase
        .strip_prefix("other ")
        .map_or((false, phrase.as_str()), |body| (true, body));
    let kwargs = fields!(py, "zones" => ("battlefield",));
    let qualified = call(
        py,
        QUALIFIED,
        "qualified_destruction_query",
        (phrase,),
        Some(&fields!(py,
        "parse_base" => attr(py, COMPILER, "fixed_affected_permanent_query")?)),
    )?;
    if !qualified.is_none() {
        return Ok(Some((qualified, exclude).into_pyobject(py)?.into_any()));
    }
    let finish = || Ok(Some(compile_query(&kwargs, exclude)?));
    match phrase {
        "permanents" => return finish(),
        "nonland permanents" => {
            kwargs.set_item("excluded_types", ("land",))?;
            return finish();
        }
        "artifact creatures" => {
            kwargs.set_item("types_all", ("artifact", "creature"))?;
            return finish();
        }
        "multicolored permanents" => {
            kwargs.set_item("minimum_color_count", 2)?;
            return finish();
        }
        "noncreature, nonland permanents" => {
            kwargs.set_item("excluded_types", ("creature", "land"))?;
            return finish();
        }
        "creatures without flying" => {
            kwargs.set_item("types_all", ("creature",))?;
            kwargs.set_item("keywords_none", ("flying",))?;
            return finish();
        }
        _ => (),
    }
    if let Some(matched) = matches(
        py,
        r"(?P<state>attacking|blocking) creatures",
        phrase,
        false,
    )? {
        let param = PyDict::new(py);
        param.set_item(matched.get_item("state")?, true)?;
        let state = call(py, QUERY, "PermanentStatePredicateSpec", (), Some(&param))?;
        kwargs.set_item("types_all", ("creature",))?;
        kwargs.set_item("state_predicate", state)?;
        return finish();
    }
    let parser = attr(py, CREATURE_SUBTYPES, "canonical_creature_subtype_surface")?;
    if let Some(matched) = matches(
        py,
        r"creatures except (?:for )?(?P<subtypes>.+)",
        phrase,
        false,
    )? {
        let raw: String = matched.get_item("subtypes")?.extract()?;
        let text = raw.replace(", and ", ", ").replace(" and ", ", ");
        let mut types = Vec::new();
        for word in text.split(',') {
            let canonical = parser.call1((word.trim(),))?;
            if canonical.is_none() {
                return Ok(None);
            }
            types.push(canonical);
        }
        kwargs.set_item("types_all", ("creature",))?;
        kwargs.set_item("excluded_subtypes", tuple(py, &types)?)?;
        return finish();
    }
    let subtype = parser.call1((phrase,))?;
    if !subtype.is_none() {
        kwargs.set_item("subtypes_all", (subtype,))?;
        return finish();
    }
    let Some(matched) = matches(
        py,
        concat!(
            r"(?:(?P<quality>legendary|basic|tapped|untapped|token|nontoken|",
            r"white|blue|black|red|green|nonartifact|noncreature|nonenchantment|nonland) )?",
            r"(?P<body>[a-z]+(?:, [a-z]+)*(?:,? and [a-z]+)?)(?P<flying> with flying)?"
        ),
        phrase,
        false,
    )?
    else {
        return Ok(None);
    };
    let body: String = matched.get_item("body")?.extract()?;
    let quality: Option<String> = matched.get_item("quality")?.extract()?;
    if body == "permanents" && quality.is_none() {
        return finish();
    }
    let land_types = attr(py, "quorune.mana", "BASIC_LAND_MANA")?;
    let land = if body == "plains" {
        Some("plains")
    } else {
        body.strip_suffix('s')
    };
    if let Some(land) = land.filter(|land| land_types.contains(*land).unwrap_or(false)) {
        kwargs.set_item("types_all", ("land",))?;
        kwargs.set_item("subtypes_all", (land,))?;
    } else if body != "permanents" {
        let replaced = body.replace(", and ", ", ").replace(" and ", ", ");
        let Some(types) = split_types(&replaced) else {
            return Ok(None);
        };
        kwargs.set_item(
            if types.len() == 1 {
                "types_all"
            } else {
                "types_any"
            },
            text_terms(py, &types)?,
        )?;
    }
    if let Some(quality) = quality.as_deref() {
        match quality {
            "legendary" => kwargs.set_item("supertypes_all", ("legendary",))?,
            "basic" => {
                if !get(kwargs.as_any(), "types_all")?.eq(("land",))? {
                    return Ok(None);
                }
                kwargs.set_item("supertypes_all", ("basic",))?;
            }
            "tapped" | "untapped" => kwargs.set_item("tapped", quality == "tapped")?,
            "token" | "nontoken" => kwargs.set_item("token", quality == "token")?,
            "white" | "blue" | "black" | "red" | "green" => {
                let code = match quality {
                    "white" => "W",
                    "blue" => "U",
                    "black" => "B",
                    "red" => "R",
                    _ => "G",
                };
                kwargs.set_item("colors_any", (code,))?;
            }
            _ => {
                if let Some(excluded) = quality.strip_prefix("non") {
                    kwargs.set_item("excluded_types", (excluded,))?;
                }
            }
        }
    }
    if !matched.get_item("flying")?.is_none() {
        if !get(kwargs.as_any(), "types_all")?.eq(("creature",))? {
            return Ok(None);
        }
        kwargs.set_item("keywords_all", ("flying",))?;
    }
    finish()
}

fn source_templates<'py>(class: &Value<'py>, mass: bool) -> PyResult<()> {
    let py = class.py();
    let prohibition = class.getattr("regeneration_prohibited")?;
    if mass {
        let spec = class.getattr("spec")?;
        if !spec.is_instance(&attr(py, AFFECTED, "AffectedPermanentSetSpec")?)? {
            return Err(error("Mass destruction requires a typed affected set"));
        }
        if !prohibition.get_type().is(&py.get_type::<PyBool>()) {
            return Err(error(
                "Mass-destruction regeneration prohibition must be boolean",
            ));
        }
        let mut schema = class.getattr("target_schema")?;
        let present = !schema.is_none();
        if present {
            schema = dict_copy(&schema)?.into_any();
            if !schema.eq(controlled_schema(
                py,
                get(&schema, "player_relation")?.eq("opponent")?,
            )?)? {
                return Err(error("Mass destruction player target is unsupported"));
            }
        }
        if spec.getattr("controller_relation")?.is(attr(
            py,
            AFFECTED,
            "PermanentControllerRelation",
        )?
        .getattr("TARGET_PLAYER")?)
            != present
        {
            return Err(error(
                "Mass destruction target schema contradicts its affected set",
            ));
        }
        attr(py, "builtins", "object")?
            .call_method1("__setattr__", (class, "target_schema", schema))?;
    } else {
        let spec = class.getattr("target_spec")?;
        let direct = attr(py, DIRECT, "DirectPermanentTargetSpec")?;
        if !spec.is_instance(&direct)?
            && !spec.is_instance(&attr(
                py,
                "quorune.rules.aura_attachment_targets",
                "AuraAttachmentTargetSpec",
            )?)?
        {
            return Err(error("Destruction target predicate is unsupported"));
        }
        if !prohibition.get_type().is(&py.get_type::<PyBool>()) {
            return Err(error(
                "Destruction regeneration prohibition must be boolean",
            ));
        }
        let owned = class.getattr("controller_owns_target")?;
        if !owned.get_type().is(&py.get_type::<PyBool>())
            || (truth(&owned)? && !spec.eq(direct.call0()?)?)
        {
            return Err(error(
                "Owned destruction targets one unqualified battlefield permanent",
            ));
        }
    }
    Ok(())
}

fn metadata<'py>(class: &Value<'py>, what: &str, mass: bool) -> PyResult<Value<'py>> {
    let py = class.py();
    let prohibit = truth(&class.getattr("regeneration_prohibited")?)?;
    let spec = class.getattr(if mass { "spec" } else { "target_spec" })?;
    let owned = !mass && truth(&class.getattr("controller_owns_target")?)?;
    if what == "id" {
        let suffix = if prohibit {
            "regeneration-prohibited-v1"
        } else if mass {
            "v1"
        } else {
            "v2"
        };
        let result = if mass {
            let fingerprint: String = spec.getattr("fingerprint")?.extract()?;
            format!(
                "destroy-fixed-set-{}-{suffix}",
                fingerprint.chars().take(16).collect::<String>()
            )
        } else {
            let subject: String = if owned {
                "permanent-you-own".into()
            } else {
                spec.getattr("slug")?.extract()?
            };
            format!("destroy-target-{subject}-{suffix}")
        };
        return Ok(string(py, &result));
    }
    if what == "target" {
        if owned {
            return call(
                py,
                "quorune.targets",
                "owned_permanent_target_schema",
                (),
                None,
            );
        }
        return spec.call_method0("to_target_schema");
    }
    if what == "effects" {
        let effect = if mass {
            let effect = fields!(py, "op" => "destroy_all", "source" => "$source", "set" => spec.call_method0("to_dict")?);
            if !prohibit
                && truth(&spec.getattr("exclude_source")?)?
                && spec.eq(source_excluding_nonland_nontoken_set(py)?)?
            {
                effect.set_item("source", "$source.zone_object")?;
                effect.set_item(SOURCE_EXCLUSION, 1)?;
            }
            effect
        } else {
            let result = call(
                py,
                DIRECT,
                "direct_target_effect",
                ("destroy",),
                Some(&fields!(py, "reference_field" => "card")),
            )?;
            dict_copy(&result.get_item(0)?)?
        };
        if prohibit {
            effect.set_item("regeneration_prohibited", true)?;
        }
        return tuple(py, &[effect.into_any()]);
    }
    let mut mechanics = vec![string(py, "destroy")];
    if mass {
        mechanics.push(string(py, "destroy-fixed-set"));
        if !spec.getattr("missing_color_version")?.is_none() {
            mechanics.push(string(py, crate::color_deficiency_destruction_py::MECHANIC));
        }
        let filter = spec.getattr("mana_value_filter")?;
        if !filter.is_none() {
            mechanics.extend(values(&filter.getattr("mechanic_ids")?)?);
        }
        if !class.getattr("target_schema")?.is_none() {
            mechanics.push(string(py, "cr-115-targets"));
        }
    } else {
        mechanics.push(string(py, "cr-115-targets"));
    }
    if prohibit {
        mechanics.push(string(py, "regeneration-prohibition"));
    }
    tuple(py, &mechanics)
}

fn make_mass<'py>(
    query: &Value<'py>,
    controller: &str,
    schema: &Value<'py>,
    exclude: bool,
    prohibit: bool,
) -> PyResult<Value<'py>> {
    let py = query.py();
    let relation = attr(py, AFFECTED, "PermanentControllerRelation")?.getattr(controller)?;
    let target = if controller == "TARGET_PLAYER" {
        string(py, "$target.0")
    } else {
        py.None().into_bound(py)
    };
    let spec = fields!(py, "query" => query, "controller_relation" => relation, "target_controller" => target, "exclude_source" => exclude);
    let spec = call(py, AFFECTED, "AffectedPermanentSetSpec", (), Some(&spec))?;
    call(
        py,
        COMPILER,
        "MassDestructionEffectTemplate",
        (),
        Some(&fields!(py, "spec" => spec,
        "target_schema" => schema, "regeneration_prohibited" => prohibit)),
    )
}

fn mass<'py>(py: Python<'py>, source: &str) -> Optional<'py> {
    let attached = call(
        py,
        "quorune.compiler.attached_destruction_sets",
        "attached_destruction_set_template",
        (source,),
        None,
    )?;
    if truth(&attached)? {
        return Ok(Some(attached));
    }
    let lowercase = normalize(py, source, true)?;
    let normalized = lowercase.strip_suffix('.').unwrap_or(&lowercase);
    let none = py.None().into_bound(py);
    if normalized == "destroy all other permanents except for lands and tokens" {
        let query = nonland_nontoken_query(py)?;
        return Ok(Some(make_mass(&query, "ANY", &none, true, false)?));
    }
    if truth(&call(
        py,
        "_np_rules_native",
        "native_missing_color_destruction_clause",
        (normalized.replace('’', "'"),),
        None,
    )?)? {
        let query = call(
            py,
            QUERY,
            "ObjectQuerySpec",
            (),
            Some(&fields!(py, "zones" => ("battlefield",), "types_all" => ("creature",))),
        )?;
        let spec = call(
            py,
            AFFECTED,
            "AffectedPermanentSetSpec",
            (),
            Some(&fields!(py, "query" => query, "missing_color_version" => 1)),
        )?;
        return Ok(Some(call(
            py,
            COMPILER,
            "MassDestructionEffectTemplate",
            (spec,),
            None,
        )?));
    }
    if normalized == "destroy all creatures that entered this turn"
        || normalized == "destroy all creatures with no counters on them"
    {
        let query = if normalized.contains("entered") {
            let state = call(
                py,
                QUERY,
                "PermanentStatePredicateSpec",
                (),
                Some(&fields!(py, "entered_this_turn" => true)),
            )?;
            call(
                py,
                QUERY,
                "ObjectQuerySpec",
                (),
                Some(
                    &fields!(py, "zones" => ("battlefield",), "types_all" => ("creature",), "state_predicate" => state),
                ),
            )?
        } else {
            call(
                py,
                QUALIFIED,
                "creature_counter_absence_query",
                (py.None(),),
                None,
            )?
        };
        return Ok(Some(make_mass(&query, "ANY", &none, false, false)?));
    }
    let (mut destruction, prohibit) = split_regen(py, source)?;
    if prohibit.is_empty()
        && destruction
            .to_lowercase()
            .replace('’', "'")
            .trim_end_matches('.')
            == "destroy all creatures you don't control and all planeswalkers you don't control"
    {
        destruction = "Destroy all creatures and planeswalkers you don't control.".into();
    }
    if !matches!(
        prohibit.as_str(),
        "" | "they"
            | "those creatures"
            | "a creature destroyed this way"
            | "creatures destroyed this way"
    ) {
        return Ok(None);
    }
    let Some(matched) = matches(
        py,
        concat!(
            r"destroy (?P<quantifier>all|each) (?P<subject>.+?)",
            r"(?P<controller> target opponent controls| target player controls| you control| you don't control| your opponents control)?\.?"
        ),
        &destruction,
        true,
    )?
    else {
        return Ok(None);
    };
    let subject: String = matched.get_item("subject")?.extract()?;
    let singular = matched
        .get_item("quantifier")?
        .call_method0("casefold")?
        .eq("each")?;
    let mut query = call(
        py,
        QUALIFIED,
        "unenchanted_creature_destruction_query",
        (&subject,),
        None,
    )?;
    if query.is_none() && !singular {
        query = call(
            py,
            QUALIFIED,
            "fixed_creature_subtype_destruction_query",
            (&subject,),
            None,
        )?;
    }
    let exclude = if query.is_none() {
        let Some(parsed) = fixed_query(py, &subject, singular)? else {
            return Ok(None);
        };
        query = parsed.get_item(0)?;
        truth(&parsed.get_item(1)?)?
    } else {
        false
    };
    let selected = matched.get_item("controller")?;
    let controller: String = if selected.is_none() {
        String::new()
    } else {
        selected.call_method0("casefold")?.extract()?
    };
    let (relation, schema) = match controller.as_str() {
        " you control" => ("ACTOR", none),
        " your opponents control" | " you don't control" => ("OPPONENTS", none),
        " target player controls" | " target opponent controls" => (
            "TARGET_PLAYER",
            controlled_schema(py, controller.contains("opponent"))?,
        ),
        _ => ("ANY", none),
    };
    Ok(Some(make_mass(
        &query,
        relation,
        &schema,
        exclude,
        !prohibit.is_empty(),
    )?))
}

fn targeted_template<'py>(
    spec: &Value<'py>,
    prohibition: bool,
    owned: bool,
) -> PyResult<Value<'py>> {
    let py = spec.py();
    call(
        py,
        COMPILER,
        "TargetedDestructionEffectTemplate",
        (spec,),
        Some(&fields!(py,
        "regeneration_prohibited" => prohibition, "controller_owns_target" => owned)),
    )
}
fn targeted<'py>(py: Python<'py>, text: &str) -> Optional<'py> {
    let (destruction, prohibit) = split_regen(py, text)?;
    if !matches!(
        prohibit.as_str(),
        "" | "it" | "that creature" | "a creature destroyed this way"
    ) {
        return Ok(None);
    }
    let Some(matched) = matches(
        py,
        r"destroy (?P<subject>(?:another )?target .+?)\.?",
        &destruction,
        true,
    )?
    else {
        return Ok(None);
    };
    let subject: String = matched.get_item("subject")?.extract()?;
    let owned = normalize(py, &subject, true)? == "target permanent you own";
    let spec = if owned {
        call(py, DIRECT, "DirectPermanentTargetSpec", (), None)?
    } else {
        call(
            py,
            DIRECT,
            "direct_permanent_target_spec",
            (&subject,),
            None,
        )?
    };
    if spec.is_none() {
        return Ok(None);
    }
    if matches!(
        prohibit.as_str(),
        "that creature" | "a creature destroyed this way"
    ) && !truth(&spec.getattr("subtypes_any")?)?
        && !spec.getattr("types_any")?.eq(("creature",))?
        && !spec.getattr("types_all")?.contains("creature")?
    {
        return Ok(None);
    }
    Ok(Some(targeted_template(&spec, !prohibit.is_empty(), owned)?))
}
fn aura_target<'py>(py: Python<'py>, text: &str) -> Optional<'py> {
    let trimmed: String = string(py, text).call_method0("strip")?.extract()?;
    let Some(matched) = matches(
        py,
        r"Destroy target Aura attached to a (?P<type>creature|land)(?P<controlled> you control)?\.",
        &trimmed,
        true,
    )?
    else {
        return Ok(None);
    };
    let subject: String = matched
        .get_item("type")?
        .call_method0("casefold")?
        .extract()?;
    let control = truth(&matched.get_item("controlled")?)?;
    if subject == "land" && control {
        return Ok(None);
    }
    let spec = call(
        py,
        "quorune.rules.aura_attachment_targets",
        "AuraAttachmentTargetSpec",
        (subject, if control { "you" } else { "any" }),
        None,
    )?;
    Ok(Some(targeted_template(&spec, false, false)?))
}
fn relative<'py>(py: Python<'py>, text: &str) -> Optional<'py> {
    let clean = normalize(py, text, true)?.replace('’', "'");
    let scope = match clean.as_str() {
        "destroy all creatures with power greater than target creature's power." => "GREATER",
        "choose target creature you control. destroy all creatures with power less than that creature's power." => {
            "LESS_THAN_CONTROLLED"
        }
        _ => return Ok(None),
    };
    let scope = attr(py, TARGET_OWNER, "RelativePowerDestructionScope")?.getattr(scope)?;
    let spec = call(
        py,
        TARGET_OWNER,
        "RelativePowerDestructionSetSpec",
        (scope, "$target.0"),
        None,
    )?;
    Ok(Some(call(
        py,
        COMPILER,
        "RelativePowerDestructionEffectTemplate",
        (spec,),
        None,
    )?))
}
fn choose_type<'py>(py: Python<'py>, text: &str) -> Optional<'py> {
    let clean: String = string(py, text)
        .call_method0("strip")?
        .call_method0("casefold")?
        .extract::<String>()?
        .replace('’', "'");
    let variant = match clean.as_str() {
        "destroy all creatures of the creature type of your choice." => "MATCHING",
        "choose a creature type. destroy all creatures that aren't of the chosen type." => {
            "NONMATCHING"
        }
        _ => return Ok(None),
    };
    let choice = attr(
        py,
        "quorune.rules.destruction_result_model",
        "ChosenCreatureTypeDestruction",
    )?
    .getattr(variant)?;
    Ok(Some(call(
        py,
        COMPILER,
        "ChosenCreatureTypeDestructionTemplate",
        (choice,),
        None,
    )?))
}
fn same_name<'py>(py: Python<'py>, text: &str) -> Optional<'py> {
    let normal = normalize(py, text, false)?;
    if let Some(kind) = typed_name_clause(&normal.to_ascii_lowercase()) {
        return Ok(Some(call(
            py,
            COMPILER,
            "SameNameAnchoredDestructionEffectTemplate",
            (kind,),
            None,
        )?));
    }
    let wanted = concat!(
        r"Destroy target nonland permanent (?:and all other permanents with the same name as that permanent|",
        r"along with every other permanent that shares a name with it)\."
    );
    if matches(py, wanted, &normal, true)?.is_none() {
        return Ok(None);
    }
    Ok(Some(call(
        py,
        COMPILER,
        "SameNameAnchoredDestructionEffectTemplate",
        (),
        None,
    )?))
}

fn typed_name_clause(text: &str) -> Option<&'static str> {
    let rest = text.strip_prefix("destroy target ")?;
    let (noun, tail) = rest.split_once(" and all other ")?;
    let kind = crate::python_qualified_destruction::named_type(noun)?;
    (tail == format!("{kind}s with the same name as that {kind}.")).then_some(kind)
}

#[cfg(test)]
mod typed_name_tests {
    use super::typed_name_clause;

    #[test]
    fn scope_is_the_same_for_anchor_and_peers() {
        let text =
            "destroy target artifact and all other artifacts with the same name as that artifact.";
        assert_eq!(typed_name_clause(text), Some("artifact"));
        assert_eq!(
            typed_name_clause(&text.replace("artifact", "land")),
            Some("land")
        );
        for near in [
            text.replace("artifacts", "permanents"),
            text.replace("that artifact", "that enchantment"),
            text.replace("artifact", "planeswalker"),
            text.replace("all other", "up to two other"),
        ] {
            assert!(typed_name_clause(&near).is_none());
        }
    }
}

#[pyclass]
pub(crate) struct DestructionCompiler;

#[pymethods]
impl DestructionCompiler {
    #[staticmethod]
    fn optional_second_same_domain(text: &str) -> Option<String> {
        let folded = text.to_ascii_lowercase();
        let (verb, rest) = folded.strip_suffix('.')?.split_once(" target ")?;
        let (first, second) = rest.split_once(" and up to one other target ")?;
        if !matches!(verb, "destroy" | "exile") || first != second {
            return None;
        }
        let plural = match first {
            "artifact" => "artifacts",
            "creature" => "creatures",
            "enchantment" => "enchantments",
            "artifact or enchantment" => "artifacts or enchantments",
            _ => return None,
        };
        Some(format!("{verb} one or two target {plural}."))
    }

    #[staticmethod]
    fn is_destroy_then_target_controller_manifest_dread(text: &str) -> bool {
        text.eq_ignore_ascii_case("Destroy target creature. Its controller manifests dread.")
    }

    #[staticmethod]
    fn is_destroy_then_target_controller_investigate(text: &str) -> bool {
        text.eq_ignore_ascii_case(
            "Destroy target creature or planeswalker. Its controller investigates.",
        )
    }

    #[staticmethod]
    fn is_target_creature_count_loss_then_wipe(text: &str) -> bool {
        text.eq_ignore_ascii_case(concat!(
            "Target opponent loses life equal to the number of creatures they control. ",
            "Then destroy all creatures."
        ))
    }

    #[staticmethod]
    fn committed_zombie_text(text: &str, source: &str) -> bool {
        !source.is_empty() && text.split_whitespace().collect::<Vec<_>>().join(" ").eq_ignore_ascii_case(
            &format!("Destroy all creatures, then return a creature card put into a graveyard this way to the battlefield under your control. It's a black Zombie in addition to its other colors and types. Exile {source}.")
        )
    }

    #[staticmethod]
    fn creature_destruction_controller_life_loss_text(text: &str) -> bool {
        text.split_whitespace()
            .collect::<Vec<_>>()
            .join(" ")
            .eq_ignore_ascii_case(concat!(
                "Destroy all creatures. Each player loses life equal to the number of creatures ",
                "they controlled that were destroyed this way."
            ))
    }

    #[staticmethod]
    fn is_all_opponents_lose_counters(text: &str) -> bool {
        text.eq_ignore_ascii_case("Each opponent loses all counters.")
    }

    #[staticmethod]
    fn revolt_mana_value_destruction_text(text: &str) -> bool {
        let normalized = text.split_whitespace().collect::<Vec<_>>().join(" ");
        let normalized = normalized.replace(" - ", " — ");
        normalized.eq_ignore_ascii_case(concat!(
            "Destroy target creature if it has mana value 2 or less. Revolt — ",
            "Destroy that creature if it has mana value 4 or less instead if a permanent left ",
            "the battlefield under your control this turn.",
        ))
    }

    #[staticmethod]
    fn revolt_mana_value_allows_destroy(mana_value: &Value<'_>, departed: bool) -> PyResult<bool> {
        mana_value.le(if departed { 4 } else { 2 })
    }

    #[staticmethod]
    fn named_regeneration_subject(text: &str) -> Option<String> {
        let (verb, subject) = text.split_once(' ')?;
        if !verb.eq_ignore_ascii_case("regenerate") {
            return None;
        }
        let subject = subject.strip_suffix('.')?;
        (!subject.is_empty()).then(|| subject.to_owned())
    }

    #[staticmethod]
    fn split_regeneration_prohibition(
        py: Python<'_>,
        text: &str,
    ) -> PyResult<(String, Option<String>)> {
        let (body, subject) = split_regen(py, text)?;
        Ok((body, (!subject.is_empty()).then_some(subject)))
    }
    #[staticmethod]
    fn singular_set_subject(py: Python<'_>, subject: &str) -> PyResult<Option<String>> {
        singular_subject(py, subject)
    }
    #[staticmethod]
    fn validate_template(template: &Value<'_>, mass: bool) -> PyResult<()> {
        source_templates(template, mass)
    }
    #[staticmethod]
    fn template_field<'py>(template: &Value<'py>, what: &str, mass: bool) -> PyResult<Value<'py>> {
        metadata(template, what, mass)
    }
    #[staticmethod]
    fn combat_damaged_creature_immediate_action(text: &str) -> Option<&'static str> {
        if text.eq_ignore_ascii_case("destroy that creature.") {
            Some("destroy")
        } else if text.eq_ignore_ascii_case("exile that creature.") {
            Some("exile")
        } else {
            None
        }
    }

    #[staticmethod]
    fn fixed_query<'py>(py: Python<'py>, subject: &str, singular: bool) -> Optional<'py> {
        fixed_query(py, subject, singular)
    }
    #[staticmethod]
    fn return_controlled_permanent_draw_text(text: &str) -> bool {
        let material = text
            .split_whitespace()
            .collect::<Vec<_>>()
            .join(" ")
            .replace('’', "'");
        material.eq_ignore_ascii_case(concat!(
            "Return target nonland permanent to its owner's hand. ",
            "If you controlled that permanent, draw a card."
        ))
    }

    #[staticmethod]
    fn linked_return_subtype_draw_text(text: &str) -> bool {
        text.split_whitespace().collect::<Vec<_>>().join(" ").eq_ignore_ascii_case(concat!(
            "Exile target creature you control, then return it to the battlefield under its owner's control. ",
            "If that creature is a Bird, Frog, Otter, or Rat, draw a card.",
        ))
    }

    #[staticmethod]
    fn committed_creature_exile_incubate_text(text: &str) -> bool {
        text.split_whitespace().collect::<Vec<_>>().join(" ").eq_ignore_ascii_case(
            "Exile all creatures. Incubate X, where X is the number of creatures exiled this way.",
        )
    }

    #[staticmethod]
    fn mass_template<'py>(py: Python<'py>, source: &str) -> Optional<'py> {
        mass(py, source)
    }
    #[staticmethod]
    fn targeted_template<'py>(py: Python<'py>, source: &str) -> Optional<'py> {
        targeted(py, source)
    }
    #[staticmethod]
    fn template<'py>(py: Python<'py>, text: &str) -> Optional<'py> {
        let grammar: [for<'a> fn(Python<'a>, &str) -> Optional<'a>; 6] = [
            same_name,
            relative,
            choose_type,
            mass,
            aura_target,
            targeted,
        ];
        for resolve in grammar {
            if let Some(result) = resolve(py, text)? {
                return Ok(Some(result));
            }
        }
        Ok(None)
    }
    #[staticmethod]
    fn folded_template<'py>(
        py: Python<'py>,
        owner: &Value<'py>,
        kind: &str,
    ) -> PyResult<Value<'py>> {
        if kind == "same_name" {
            let restriction = owner.getattr("permanent_type")?;
            if !restriction.is_none() {
                return crate::python_qualified_destruction::typed_name_template(
                    &restriction,
                    &text_terms(py, DESTRUCTION_TAGS)?,
                );
            }
            return tuple(
                py,
                &[
                    attr(py, TARGET_OWNER, "SAME_NAME_ANCHORED_DESTRUCTION_TEMPLATE")?,
                    tuple(
                        py,
                        &[call(
                            py,
                            TARGET_OWNER,
                            "same_name_anchored_destruction_effect",
                            (),
                            None,
                        )?],
                    )?,
                    call(
                        py,
                        TARGET_OWNER,
                        "same_name_anchored_destruction_target_schema",
                        (),
                        None,
                    )?,
                    text_terms(py, DESTRUCTION_TAGS)?,
                ],
            );
        }
        if kind == "choose" {
            let scope = owner.getattr("scope")?;
            let id = format!(
                "destroy-chosen-creature-type-{}-v1",
                scope.getattr("value")?.str()?
            );
            return tuple(
                py,
                &[
                    string(py, &id),
                    tuple(py, &[scope.call_method0("choice_effect")?])?,
                    py.None().into_bound(py),
                    text_terms(py, &DESTRUCTION_TAGS[..2])?,
                ],
            );
        }
        let spec = owner.getattr("spec")?;
        let id = format!(
            "destroy-relative-power-{}-v1",
            spec.getattr("scope")?.getattr("value")?.str()?
        );
        let body = fields!(py, "op" => "destroy_all", "source" => "$source", "set" => spec.call_method0("to_dict")?);
        tuple(
            py,
            &[
                string(py, &id),
                tuple(py, &[body.into_any()])?,
                spec.call_method0("target_schema")?,
                text_terms(py, DESTRUCTION_TAGS)?,
            ],
        )
    }
}
