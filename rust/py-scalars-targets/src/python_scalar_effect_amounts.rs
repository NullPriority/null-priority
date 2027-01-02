//! Scalar compiler orchestration over the existing Python result owners.
//!
//! The interpreter supplies the bounded regex workset and the existing typed
//! descriptors. Source and result decisions stay here; callers keep the same
//! Python compiler callback and serialized descriptor interfaces.

use pyo3::exceptions::{PyTypeError, PyValueError};
use pyo3::prelude::*;
use pyo3::types::{PyDict, PyList, PySet, PyString, PyTuple};

use np_python_bridge::python_recursion::RecursiveCall;

use np_python_bridge::python_scalar_bridge::{
    Optional, Value, attr, call, dict_copy, exact_fields, exact_int, fields, get, get_string, map,
    optional, project_children, query_amount_error, sequence, string, truth, tuple, values,
};

const AMOUNT_MODEL: &str = "quorune.scalar_effect_amount_model";
const HISTORY_MODEL: &str = "quorune.public_history_query_model";
const QUERY_AMOUNT: &str = "quorune.query_effect_amount_model";
const DECLARED_AMOUNTS: &str = "quorune.compiler.declared_effect_amounts";
const SCALAR_MECHANIC: &str = "scalar-effect-amount";
const HASTE_MARKER: &str = "committed-cast-mana-value:created-token-haste";
const HISTORY: &[(&str, &str)] = &[
    ("the amount of life you gained this turn", "life_gained"),
    ("the amount of life you lost this turn", "life_lost"),
    ("the number of spells you've cast this turn", "spells_cast"),
    ("the number of spells you cast this turn", "spells_cast"),
    ("the number of cards you've drawn this turn", "cards_drawn"),
    ("the number of cards you drew this turn", "cards_drawn"),
    (
        "the number of cards you've discarded this turn",
        "cards_discarded",
    ),
    (
        "the number of cards you discarded this turn",
        "cards_discarded",
    ),
    (
        "the number of permanents you've sacrificed this turn",
        "permanents_sacrificed",
    ),
    (
        "the number of creatures that died this turn",
        "creatures_died",
    ),
    (
        "the number of creatures that entered under your control this turn",
        "creatures_entered",
    ),
];

fn fold(py: Python<'_>, text: &str) -> PyResult<String> {
    PyString::new(py, text).call_method0("casefold")?.extract()
}

fn trim(py: Python<'_>, text: &str) -> PyResult<String> {
    PyString::new(py, text).call_method0("strip")?.extract()
}

fn normalize_space(py: Python<'_>, text: &str) -> PyResult<String> {
    let parts: Vec<String> = PyString::new(py, text).call_method0("split")?.extract()?;
    Ok(parts.join(" "))
}

struct Workset<'py> {
    py: Python<'py>,
    module: Bound<'py, PyModule>,
    ignore_case: Value<'py>,
}

impl<'py> Workset<'py> {
    fn new(py: Python<'py>) -> PyResult<Self> {
        let module = py.import("quorune.compiler.regex_working_set")?;
        let ignore_case = module.getattr("I")?;
        Ok(Self {
            py,
            module,
            ignore_case,
        })
    }

    fn captures(
        &self,
        operation: &str,
        pattern: &str,
        text: &str,
        insensitive: bool,
    ) -> Optional<'py> {
        let operation = self.module.getattr(operation)?;
        let value = if insensitive {
            operation.call1((pattern, text, &self.ignore_case))?
        } else {
            operation.call1((pattern, text))?
        };
        Ok(optional(value))
    }

    fn full(&self, pattern: &str, text: &str) -> Optional<'py> {
        self.captures("fullmatch", pattern, text, true)
    }

    fn is_full(&self, pattern: &str, text: &str) -> PyResult<bool> {
        Ok(self.full(pattern, text)?.is_some())
    }

    fn is_match(&self, pattern: &str, text: &str) -> PyResult<bool> {
        Ok(self.captures("match", pattern, text, true)?.is_some())
    }

    fn is_search(&self, pattern: &str, text: &str) -> PyResult<bool> {
        Ok(self.captures("search", pattern, text, true)?.is_some())
    }

    fn sub(&self, pattern: &str, replacement: &str, text: &str, count: usize) -> PyResult<String> {
        self.module
            .call_method1(
                "sub",
                (pattern, replacement, text, count, &self.ignore_case),
            )?
            .extract()
    }

    fn count(&self, pattern: &str, text: &str) -> PyResult<usize> {
        self.module
            .call_method1("findall", (pattern, text, &self.ignore_case))?
            .len()
    }
}

fn group(captures: &Value<'_>, key: &str) -> PyResult<String> {
    captures.get_item(key)?.extract()
}

fn maybe_group(captures: &Value<'_>, key: &str) -> PyResult<Option<String>> {
    captures.get_item(key)?.extract()
}

fn origin<'py>(py: Python<'py>, name: &str) -> PyResult<Value<'py>> {
    attr(py, AMOUNT_MODEL, "ScalarAmountOrigin")?.getattr(name)
}

fn scalar_spec<'py>(
    py: Python<'py>,
    name: &str,
    kwargs: Option<&Bound<'py, PyDict>>,
) -> PyResult<Value<'py>> {
    call(
        py,
        AMOUNT_MODEL,
        "ScalarEffectAmountSpec",
        (origin(py, name)?,),
        kwargs,
    )
}

fn history_spec<'py>(py: Python<'py>, fact: &str) -> PyResult<Value<'py>> {
    scalar_spec(py, "HISTORY", Some(&fields!(py, "history_fact" => fact)))
}

fn history_count_spec<'py>(py: Python<'py>, query: Value<'py>) -> PyResult<Value<'py>> {
    scalar_spec(
        py,
        "HISTORY_COUNT",
        Some(&fields!(py, "schema_version" => 10, "history_count" => query)),
    )
}

fn to_wire<'py>(value: &Value<'py>) -> PyResult<Value<'py>> {
    value.call_method0("to_dict")
}

fn source_reference<'py>(py: Python<'py>, name: &str) -> PyResult<Value<'py>> {
    call(
        py,
        "quorune.rules.source_references",
        "SourceReferenceSpec",
        (name,),
        None,
    )
}

fn source_pattern(py: Python<'_>, name: &str) -> PyResult<String> {
    source_reference(py, name)?
        .getattr("regex_pattern")?
        .extract()
}

fn result<'py>(
    py: Python<'py>,
    name: &str,
    effects: &[Value<'py>],
    schema: Value<'py>,
    mechanics: &[&str],
) -> PyResult<Value<'py>> {
    Ok(PyTuple::new(
        py,
        [
            string(py, name),
            tuple(py, effects)?,
            schema,
            PyTuple::new(py, mechanics)?.into_any(),
        ],
    )?
    .into_any())
}

fn with_value<'py>(effect: &Value<'py>, field: &str, value: Value<'py>) -> PyResult<Value<'py>> {
    let copy = dict_copy(effect)?;
    copy.set_item(field, value)?;
    Ok(copy.into_any())
}

fn merge_mechanics<'py>(
    py: Python<'py>,
    base: &Value<'py>,
    extra: &[Value<'py>],
    unique: bool,
) -> PyResult<Value<'py>> {
    let mut mechanics = values(base)?;
    mechanics.extend(extra.iter().cloned());
    let combined = tuple(py, &mechanics)?;
    if !unique {
        return Ok(combined);
    }
    let dictionary = py
        .import("builtins")?
        .getattr("dict")?
        .call_method1("fromkeys", (combined,))?;
    Ok(py
        .import("builtins")?
        .getattr("tuple")?
        .call1((dictionary,))?)
}

fn characteristic<'py>(
    rules: &Workset<'py>,
    value: &str,
    source_name: &str,
    body: &str,
    schema: &Value<'py>,
    event: Option<&str>,
    source_event: bool,
) -> Optional<'py> {
    let py = rules.py;
    if event == Some("creature.dies")
        && value.eq_ignore_ascii_case("the power of the creature that died")
        && body.eq_ignore_ascii_case("put X +1/+1 counters on target creature you control")
    {
        // The new target receives counters. Its own power is irrelevant to X.
        return Ok(Some(scalar_spec(
            py,
            "EVENT_OBJECT",
            Some(&fields!(py, "characteristic" => "power")),
        )?));
    }
    let source_value = string(py, value);
    let hand = call(
        py,
        "quorune.compiler.target_hand_amount_templates",
        "target_hand_count_producer",
        (source_value.clone(), schema.clone()),
        None,
    )?;
    if let Some(hand) = optional(hand) {
        return Ok(Some(hand));
    }
    let aggregate = call(
        py,
        "quorune.compiler.public_characteristic_aggregates",
        "public_characteristic_aggregate",
        (source_value,),
        None,
    )?;
    if let Some(aggregate) = optional(aggregate) {
        return Ok(Some(aggregate));
    }
    if let Some(counter) = rules.full(
        r"(?:the )?number of (?P<counter>[A-Za-z0-9+/-]+) counters? on (?P<reference>.+)",
        value,
    )? {
        let source = format!(
            r"(?:this (?:artifact|aura|creature|enchantment|equipment|land|permanent|token)|{})",
            source_pattern(py, source_name)?
        );
        let reference = group(&counter, "reference")?;
        let direct = rules.is_full(&source, &reference)?;
        let pronoun = matches!(fold(py, &reference)?.as_str(), "it" | "him" | "her");
        let source_subject = rules.is_match(&format!(r"{source} (?:deals|gets|gains)\b"), body)?;
        if !direct && !(pronoun && (source_event || source_subject)) {
            return Ok(None);
        }
        let amount = (|| {
            let name = call(
                py,
                "quorune.counter_names",
                "normalized_counter_name",
                (&group(&counter, "counter")?,),
                None,
            )?;
            scalar_spec(
                py,
                "SOURCE",
                Some(&fields!(py, "counter_name" => name, "schema_version" => 2)),
            )
        })();
        return match amount {
            Ok(value) => Ok(Some(value)),
            Err(error) if error.is_instance_of::<PyValueError>(py) => Ok(None),
            Err(error) => Err(error),
        };
    }
    let Some(capture) = rules.full(
        r"(?P<reference>.+?) (?P<field>power|toughness|mana value)",
        value,
    )?
    else {
        return Ok(None);
    };
    let raw_reference = group(&capture, "reference")?;
    let reference = fold(py, &raw_reference)?;
    let field = fold(py, &group(&capture, "field")?)?.replace(' ', "_");
    if reference.replace('’', "'") == "that spell's"
        && field == "mana_value"
        && event == Some("spell.cast")
    {
        return Ok(Some(scalar_spec(
            py,
            "CAST_SPELL_MANA_VALUE",
            Some(&fields!(py,
            "characteristic" => "mana_value", "schema_version" => 8)),
        )?));
    }
    let source = format!(
        r"(?:this (?:creature|permanent|artifact|land|enchantment)|{})",
        source_pattern(py, source_name)?
    );
    let matching_source = rules.is_full(&format!("{source}['’]s"), &raw_reference)?
        || (reference == "its"
            && (rules.is_match(&format!(r"{source} (?:gets|deals|gains)\b"), body)?
                || (source_event
                    && rules.is_match(r"(?:it|him|her) (?:gets|deals|gains)\b", body)?)));
    let exact_references = matches!(
        reference.as_str(),
        "its" | "that creature's" | "that permanent's" | "that artifact's" | "that land's"
    );
    let amount_origin = if matching_source {
        "SOURCE"
    } else {
        let battlefield =
            map(schema)? && get(schema, "zones")?.eq(PyList::new(py, ["battlefield"])?)?;
        if (reference == "its"
            || rules.is_full(
                r"that (?:creature|permanent|artifact|land)['’]s",
                &reference,
            )?)
            && battlefield
            && get(schema, "count")?.eq(1)?
            && !truth(&get(schema, "up_to")?)?
            && rules.count(r"\btarget\b", body)? == 1
        {
            "TARGET"
        } else if exact_references && battlefield {
            return Ok(None);
        } else if reference == "its" && source_event {
            "SOURCE"
        } else if exact_references
            && matches!(
                event,
                Some(
                    "permanent.enter"
                        | "artifact.enter"
                        | "creature.enter"
                        | "creature.dies"
                        | "permanent.leave"
                        | "permanent.graveyard"
                        | "artifact.graveyard"
                )
            )
        {
            "EVENT_OBJECT"
        } else {
            return Ok(None);
        }
    };
    Ok(Some(scalar_spec(
        py,
        amount_origin,
        Some(&fields!(py, "characteristic" => field)),
    )?))
}

struct ParsedAmount<'py> {
    body: String,
    quantity: String,
    producer: Option<Value<'py>>,
    multiplier: i64,
    source_definition: bool,
}

impl<'py> ParsedAmount<'py> {
    fn counted(body: String, producer: Value<'py>, multiplier: i64) -> Self {
        Self {
            body,
            quantity: String::new(),
            producer: Some(producer),
            multiplier,
            source_definition: false,
        }
    }

    fn described(body: String, quantity: String, multiplier: i64, source_definition: bool) -> Self {
        Self {
            body,
            quantity,
            producer: None,
            multiplier,
            source_definition,
        }
    }
}

fn counted_history<'py>(rules: &Workset<'py>, text: &str) -> PyResult<Option<ParsedAmount<'py>>> {
    let Some(capture) = rules.full(
        concat!(
            r"(?:Draw a card|Create (?:a|an|one) (?P<token>[^.]+? token)) for each ",
            r"(?P<subject>card you(?:['’]ve)? discarded this turn|creature that died this turn)\."
        ),
        text,
    )?
    else {
        return Ok(None);
    };
    let body = match maybe_group(&capture, "token")? {
        Some(token) => format!("Create X {token}s."),
        None => "Draw X cards.".into(),
    };
    let subject = fold(rules.py, &group(&capture, "subject")?)?;
    let fact = if subject.starts_with("card ") {
        "cards_discarded"
    } else {
        "creatures_died"
    };
    Ok(Some(ParsedAmount::counted(
        body,
        history_spec(rules.py, fact)?,
        1,
    )))
}

fn death_history<'py>(
    rules: &Workset<'py>,
    subject: &str,
    own_death_query: &Value<'py>,
) -> Optional<'py> {
    let py = rules.py;
    if fold(py, subject)?
        == "nontoken creature put into your graveyard from the battlefield this turn"
    {
        let query = own_death_query.call0()?;
        return Ok(Some(history_count_spec(py, query)?));
    }
    let Some(capture) = rules.full(
        r"(?P<quality>.+?) that died(?P<controlled> under your control)? this turn",
        subject,
    )?
    else {
        return Ok(None);
    };
    let quality = fold(py, &group(&capture, "quality")?)?;
    let relation = if maybe_group(&capture, "controlled")?.is_some() {
        "controller"
    } else {
        "any_player"
    };
    let query = if matches!(quality.as_str(), "creature" | "creatures") {
        if relation == "any_player" {
            return Ok(Some(history_spec(py, "creatures_died")?));
        }
        call(
            py,
            HISTORY_MODEL,
            "PublicHistoryQuerySpec",
            ("creature_died",),
            Some(&fields!(py, "relation" => relation)),
        )?
    } else if matches!(quality.as_str(), "nontoken creature" | "nontoken creatures") {
        call(
            py,
            HISTORY_MODEL,
            "PublicHistoryQuerySpec",
            ("permanent_died",),
            Some(
                &fields!(py, "relation" => relation, "types_all" => ("creature",), "schema_version" => 3, "token" => false),
            ),
        )?
    } else {
        let subtype = call(
            py,
            "quorune.creature_subtypes",
            "canonical_creature_subtype_surface",
            (&quality,),
            None,
        )?;
        if subtype.is_none() {
            return Ok(None);
        }
        call(
            py,
            HISTORY_MODEL,
            "PublicHistoryQuerySpec",
            ("permanent_died",),
            Some(
                &fields!(py, "relation" => relation, "schema_version" => 3, "creature_subtype" => subtype),
            ),
        )?
    };
    Ok(Some(history_count_spec(py, query)?))
}

fn counted_death<'py>(
    rules: &Workset<'py>,
    text: &str,
    source_event: bool,
    own_death_query: &Value<'py>,
) -> PyResult<Option<ParsedAmount<'py>>> {
    if source_event {
        if let Some(damage) = rules.full(
            r"It deals damage to any target equal to the number of (?P<subject>.+?)\.",
            text,
        )? {
            return Ok(
                death_history(rules, &group(&damage, "subject")?, own_death_query)?.map(|spec| {
                    ParsedAmount::counted("It deals X damage to any target.".into(), spec, 1)
                }),
            );
        }
    }
    let Some(capture) = rules.full(r"(?P<result>.+?) for each (?P<subject>.+?)\.", text)? else {
        return Ok(None);
    };
    let Some(producer) = death_history(rules, &group(&capture, "subject")?, own_death_query)?
    else {
        return Ok(None);
    };
    let printed = group(&capture, "result")?;
    let (body, multiplier) = if rules.is_full(r"Draw a card", &printed)? {
        ("Draw X cards.".into(), 1)
    } else if let Some(token) =
        rules.full(r"Create (?:a|an|one) (?P<definition>.+? token)", &printed)?
    {
        (format!("Create X {}s.", group(&token, "definition")?), 1)
    } else if let Some(life) = rules.full(r"(?:You )?gain (?P<amount>[12]) life", &printed)? {
        let multiplier = if group(&life, "amount")? == "1" { 1 } else { 2 };
        ("You gain X life.".into(), multiplier)
    } else if let Some(counter) = rules.full(
        r"Put (?:a|an|one) (?P<name>[a-z0-9+/-]+) counter on (?P<receiver>.+)",
        &printed,
    )? {
        (
            format!(
                "Put X {} counters on {}.",
                group(&counter, "name")?,
                group(&counter, "receiver")?
            ),
            1,
        )
    } else {
        return Ok(None);
    };
    Ok(Some(ParsedAmount::counted(body, producer, multiplier)))
}

fn target_creature_power<'py>(rules: &Workset<'py>, text: &str) -> Optional<'py> {
    let py = rules.py;
    let draw = rules.is_full(
        r"Draw cards equal to the power of target creature you control[.]?",
        text,
    )?;
    let controller_life = rules.is_full(
        r"(?:You )?gain life equal to the power of target creature you control[.]?",
        text,
    )?;
    let any_life = rules.is_full(
        r"(?:You )?gain life equal to target creature['’]s power[.]?",
        text,
    )?;
    if !draw && !controller_life && !any_life {
        return Ok(None);
    }
    let operation = if draw { "draw" } else { "life" };
    let subject = if any_life {
        "target creature"
    } else {
        "target creature you control"
    };
    let schema = call(
        py,
        "quorune.compiler.direct_target",
        "direct_permanent_target_spec",
        (subject,),
        None,
    )?
    .call_method0("to_target_schema")?;
    let effect = call(
        py,
        "quorune.rules.target_creature_power_results",
        "target_creature_power_effect",
        (operation,),
        None,
    )?;
    Ok(Some(result(
        py,
        "fixed-target-creature-power-v16",
        &[effect],
        schema,
        &[
            SCALAR_MECHANIC,
            "cr-115-targets",
            if draw {
                "cr-121-drawing-a-card"
            } else {
                "cr-119-life"
            },
        ],
    )?))
}

fn turn_damage_recovery<'py>(rules: &Workset<'py>, text: &str, source_name: &str) -> Optional<'py> {
    let py = rules.py;
    let Some(capture) = rules.full(concat!(r"You gain life equal to the damage dealt to you this turn[.] ",
        r"(?P<source>[^.]+?) deals damage to target creature you control equal to the damage dealt to you this turn[.]"),
        &normalize_space(py, text)?)? else { return Ok(None) };
    let source = group(&capture, "source")?;
    if fold(py, &source)? != "this spell"
        && !truth(&source_reference(py, source_name)?.call_method1("matches", (&source,))?)?
    {
        return Ok(None);
    }
    let shape = call(
        py,
        "quorune.rules.damage_capability_shapes",
        "turn_damage_recovery_shape",
        (),
        None,
    )?;
    let effects = shape.get_item(0)?;
    let target = shape.get_item(1)?;
    let mechanic = attr(
        py,
        "quorune.compiler.fixed_effect_clause_sequences",
        "FIXED_EFFECT_CLAUSE_SEQUENCE_MECHANIC",
    )?
    .extract::<String>()?;
    Ok(Some(result(
        py,
        "turn-damage-recovery-v1",
        &values(&effects)?,
        target,
        &[
            SCALAR_MECHANIC,
            &mechanic,
            "cr-119-life",
            "cr-120-damage",
            "cr-115-targets",
        ],
    )?))
}

fn normalize_scalar_text<'py>(
    rules: &Workset<'py>,
    text: &str,
    source_name: &str,
    event: Option<&str>,
) -> PyResult<String> {
    let py = rules.py;
    let mut text = trim(py, text)?;
    if rules.is_full(r"Until end of turn, target creature gains trample and gets \+1/\+0 for each card you['’]ve drawn this turn\.", &text)? {
        text = "Target creature gets +X/+0 and gains trample until end of turn, where X is the number of cards you've drawn this turn.".into();
    }
    text = call(
        py,
        "quorune.compiler.target_hand_amount_templates",
        "normalized_target_hand_damage",
        (&text, source_name),
        None,
    )?
    .extract()?;
    if event == Some("spell.cast") {
        if let Some(counter) = rules.full(
            concat!(
                r"Put a number of (?P<counter>[A-Za-z0-9+/-]+) counters equal to ",
                r"(?P<value>that spell['’]s mana value) on (?P<receiver>[^.]+?)\.?"
            ),
            &text,
        )? {
            text = format!(
                "Put X {} counters on {}, where X is {}.",
                group(&counter, "counter")?,
                group(&counter, "receiver")?,
                group(&counter, "value")?
            );
        }
    }
    if let Some(tokens) = rules.full(
        r"Create a number of (?P<definition>[^.]+? tokens?) equal to (?P<value>[^.]+?)\.?",
        &text,
    )? {
        text = format!(
            "Create X {}, where X is {}.",
            group(&tokens, "definition")?,
            group(&tokens, "value")?
        );
    }
    if let Some(counter) = rules.full(
        concat!(
            r"Create (?:a|an|one) (?P<definition>[^.]+? token(?: with [^.]+?)?) ",
            r"for each (?P<value>[^.]+? counters? on [^.]+?)\."
        ),
        &text,
    )? {
        let definition = rules.sub(r"\btoken\b", "tokens", &group(&counter, "definition")?, 1)?;
        text = format!(
            "Create X {definition}, where X is the number of {}.",
            group(&counter, "value")?
        );
    }
    Ok(text)
}

fn parse_amount<'py>(
    rules: &Workset<'py>,
    text: &str,
    event: Option<&str>,
    source_event: bool,
    host: &Value<'py>,
) -> PyResult<Option<ParsedAmount<'py>>> {
    let py = rules.py;
    if let Some(defined) = rules.full(
        r"(?P<body>[^.]+?), where X is (?:equal to )?(?P<value>.+?)\.?",
        text,
    )? {
        return Ok(Some(ParsedAmount::described(
            group(&defined, "body")?,
            group(&defined, "value")?.trim_end_matches('.').into(),
            1,
            true,
        )));
    }
    if let Some(distinct) = rules.full(r"Draw a card for each (?P<value>different .+?)\.", text)? {
        let aggregate = call(
            py,
            "quorune.compiler.public_characteristic_aggregates",
            "public_characteristic_aggregate",
            (&group(&distinct, "value")?,),
            None,
        )?;
        return Ok(optional(aggregate)
            .map(|producer| ParsedAmount::counted("Draw X cards.".into(), producer, 1)));
    }
    if rules.is_full(
        concat!(
            "This creature deals damage equal to the number of Goblins that entered ",
            "the battlefield under your control this turn to any target[.]"
        ),
        text,
    )? {
        let query = call(
            py,
            HISTORY_MODEL,
            "controlled_subtype_entry_query",
            ("goblin",),
            None,
        )?;
        return Ok(Some(ParsedAmount::counted(
            "This creature deals X damage to any target.".into(),
            history_count_spec(py, query)?,
            1,
        )));
    }
    if let Some(counted) = counted_history(rules, text)? {
        return Ok(Some(counted));
    }
    if let Some(death) = counted_death(
        rules,
        text,
        source_event,
        &host.get_item("own_death_query")?,
    )? {
        return Ok(Some(death));
    }

    let count_pattern: String =
        attr(py, "quorune.compiler.fixed_numbers", "FIXED_COUNT_PATTERN")?.extract()?;
    if let Some(counter_life) = rules.full(
        &format!(
            concat!(
                r"(?:You )?(?P<verb>gain|lose) (?P<count>{}) life ",
                r"for each (?P<counter>[A-Za-z0-9+/-]+) counters? on (?P<reference>.+?)\."
            ),
            count_pattern
        ),
        text,
    )? {
        let multiplier: i64 = call(
            py,
            "quorune.compiler.fixed_numbers",
            "fixed_number",
            (&group(&counter_life, "count")?,),
            None,
        )?
        .extract()?;
        if multiplier <= 0 {
            return Ok(None);
        }
        let verb = fold(py, &group(&counter_life, "verb")?)?;
        let quantity = format!(
            "the number of {} counters on {}",
            group(&counter_life, "counter")?,
            group(&counter_life, "reference")?
        );
        return Ok(Some(ParsedAmount::described(
            format!("You {verb} X life."),
            quantity,
            multiplier,
            false,
        )));
    }
    if let Some(each) = rules.full(concat!(r"(?P<head>Draw a card|Each player draws a card|(?:You |Target player |Target opponent )?gain 1 life|Create (?:a|one) .+? token) ",
        r"for each (?P<counter>[A-Za-z0-9+/-]+) counters? on (?P<reference>.+?)\."), text)? {
        let head = group(&each, "head")?;
        let body = rules.sub(r"^Draw a card$", "Draw X cards", &head, 0)?;
        let body = rules.sub(r"^Each player draws a card$", "Each player draws X cards", &body, 0)?;
        let body = rules.sub(r"\bgain 1 life\b", "gain X life", &body, 0)?;
        let body = rules.sub(r"^Create (?:a|one) (.+) token$", r"Create X \1 tokens", &body, 0)? + ".";
        let quantity = format!("the number of {} counters on {}", group(&each, "counter")?, group(&each, "reference")?);
        return Ok(Some(ParsedAmount::described(body, quantity, 1, false)));
    }
    let amount_event = host.get_item("amount_events")?.contains(event)?;
    if amount_event && rules.is_search(r"\bthat (?:many|much)\b", text)? {
        if rules.is_search(r"\b(?:where|if|unless|for each|this way)\b", text)? {
            return Ok(None);
        }
        let body = rules.sub(r"\bthat (?:many|much)\b", "X", text, 0)?;
        return Ok(Some(ParsedAmount::counted(
            body,
            scalar_spec(py, "EVENT_AMOUNT", None)?,
            1,
        )));
    }
    let Some(equal) = rules.full(r"(?P<head>.+?) equal to (?P<twice>twice )?(?P<quantity>.+?)(?P<tail> to .+| until end of turn)?\.?", text)? else {
        return Ok(None);
    };
    let tail = maybe_group(&equal, "tail")?.unwrap_or_default();
    let mut body = format!(
        "{} X{}.",
        group(&equal, "head")?,
        tail.trim_end_matches('.')
    );
    for (pattern, replacement) in [
        (r"\bdraw cards X\b", "Draw X cards"),
        (r"\b(mills?) cards X\b", r"\1 X cards"),
        (r"\b(deals?) damage X\b", r"\1 X damage"),
        (r"\b(deals?) damage to ([^.]+) X\.", r"\1 X damage to \2."),
        (r"\b(gain|gains|lose|loses) life X\b", r"\1 X life"),
    ] {
        body = rules.sub(pattern, replacement, &body, 0)?;
    }
    let multiplier = if maybe_group(&equal, "twice")?.is_some() {
        2
    } else {
        1
    };
    Ok(Some(ParsedAmount::described(
        body,
        group(&equal, "quantity")?.trim_end_matches('.').into(),
        multiplier,
        false,
    )))
}

#[pyclass]
struct CanonicalFixedCompiler {
    compile_fixed: Py<PyAny>,
    source_event: bool,
}

#[pymethods]
impl CanonicalFixedCompiler {
    fn __call__<'py>(&self, py: Python<'py>, text: &str) -> PyResult<Value<'py>> {
        let mut text = string(py, text);
        if self.source_event {
            let damage = call(
                py,
                "quorune.compiler.damage_templates",
                "source_pronoun_damage_effect_template",
                (text.clone(),),
                None,
            )?;
            if !damage.is_none() {
                return damage.call_method0("compiled");
            }
            let normalized = call(
                py,
                "quorune.compiler.source_self_effect_templates",
                "normalized_source_result_body",
                (text.clone(),),
                None,
            )?;
            if truth(&normalized)? {
                text = normalized
            }
        }
        let result = self.compile_fixed.bind(py).call1((text,))?;
        let effects = result.get_item(1)?;
        if effects.len()? == 1 {
            let original = effects.get_item(0)?;
            if get(&original, "op")?.eq("modify_stats_until_end_of_turn")?
                && get(&original, "card")?.eq("$source")?
            {
                let values = fields!(py, "source_kind" => "query-stat-modifier", "power" => original.get_item("power")?,
                                     "toughness" => original.get_item("toughness")?);
                return call(
                    py,
                    "quorune.compiler.fixed_target_effect_sequences",
                    "FixedSourceCharacteristicsTemplate",
                    (),
                    Some(&values),
                )?
                .call_method0("compiled");
            }
        }
        Ok(result)
    }
}

fn amount_producer<'py>(
    rules: &Workset<'py>,
    parsed: &ParsedAmount<'py>,
    fixed: &Value<'py>,
    source_name: &str,
    event: Option<&str>,
    source_event: bool,
    host: &Value<'py>,
) -> Optional<'py> {
    let py = rules.py;
    let lowered_quantity = fold(py, &parsed.quantity)?;
    let normalized_quantity = normalize_space(py, &lowered_quantity)?;
    let mut fact = get_string(&host.get_item("history")?, &normalized_quantity)?;
    if event.is_none()
        && parsed.multiplier == 1
        && truth(&host.get_item("other_damage")?.call1((
            &parsed.quantity,
            &parsed.body,
            source_name,
        ))?)?
    {
        fact = Some(
            attr(
                py,
                "quorune.other_spell_history_model",
                "OTHER_CAST_MANA_VALUE_FACT",
            )?
            .extract()?,
        );
    }
    if event == Some("step.begin") {
        if fold(py, &parsed.body)? == "put x +1/+1 counters on target creature you control"
            && lowered_quantity.replace('’', "'")
                == "the number of cards you've drawn this turn minus one"
        {
            fact = Some(attr(py, AMOUNT_MODEL, "CONTROLLER_EXCESS_DRAWS_FACT")?.extract()?);
        }
        let effects = fixed.get_item(1)?;
        if normalized_quantity == "the number of tokens you created this turn"
            && fixed.get_item(2)?.is_none()
            && effects.len()? == 1
            && get(&effects.get_item(0)?, "op")?.eq("create_token")?
        {
            let token_creation = attr(py, HISTORY_MODEL, "TOKEN_CREATION_FACT")?;
            if attr(py, AMOUNT_MODEL, "HISTORY_FACTS")?.contains(&token_creation)? {
                fact = Some(token_creation.extract()?);
            }
        }
    }
    if let Some(fact) = fact {
        return history_spec(py, &fact).map(Some);
    }
    if normalized_quantity == "your speed" {
        return scalar_spec(py, "CONTROLLER_SPEED", None).map(Some);
    }
    if let Some(subject) = rules.full(r"the number of (.+)", &parsed.quantity)? {
        if let Some(amount) = death_history(
            rules,
            &subject.get_item(1)?.extract::<String>()?,
            &host.get_item("own_death_query")?,
        )? {
            return Ok(Some(amount));
        }
    }
    let arguments = fields!(py, "source_name" => source_name, "body" => &parsed.body,
                            "schema" => fixed.get_item(2)?, "event" => event, "source_event" => source_event);
    Ok(optional(
        host.get_item("characteristic")?
            .call((&parsed.quantity,), Some(&arguments))?,
    ))
}

fn scalar_binding<'py>(
    py: Python<'py>,
    normalized: &str,
    source_definition: bool,
) -> PyResult<Value<'py>> {
    if !source_definition {
        return Ok(py.None().into_bound(py));
    }
    let encoded = PyString::new(py, normalized).call_method1("encode", ("utf-8",))?;
    let digest: String = call(py, "hashlib", "sha256", (encoded,), None)?
        .call_method0("hexdigest")?
        .extract()?;
    Ok(string(py, &format!("scalar:x:{}", &digest[..24])))
}

fn project_declared_amount<'py>(
    value: &Value<'py>,
    producer: &Value<'py>,
    multiplier: i64,
    binding: &Value<'py>,
) -> PyResult<Value<'py>> {
    let py = value.py();
    let _guard = RecursiveCall::enter(py, c" while projecting a declared scalar amount")?;
    let mapping = map(value)?;
    if mapping && get(value, "kind")?.eq("cast_x_effect_amount")? {
        let cast =
            attr(py, QUERY_AMOUNT, "CastXAmountSpec")?.call_method1("from_dict", (value,))?;
        let sign: i64 = cast.getattr("coefficient")?.extract()?;
        let kwargs = fields!(py, "coefficient" => sign * multiplier, "binding_id" => binding);
        return to_wire(&call(
            py,
            "dataclasses",
            "replace",
            (producer,),
            Some(&kwargs),
        )?);
    }
    project_children(value, mapping, |child, _| {
        project_declared_amount(child, producer, multiplier, binding)
    })
}

struct CompilerInputs<'a, 'py> {
    fixed: &'a Value<'py>,
    recursive: &'a Value<'py>,
    host: &'a Value<'py>,
}

fn compile_scalar<'py>(
    rules: &Workset<'py>,
    text: &str,
    source_name: &str,
    event: Option<&str>,
    source_event: bool,
    input: &CompilerInputs<'_, 'py>,
) -> Optional<'py> {
    let py = rules.py;
    if event.is_none() {
        if let Some(recovery) = turn_damage_recovery(rules, text, source_name)? {
            return Ok(Some(recovery));
        }
    }
    let trimmed = trim(py, text)?;
    if let Some(power) = target_creature_power(rules, &trimmed)? {
        return Ok(Some(power));
    }
    if rules.is_full(
        concat!(
            r"(?:Mega Flare — )?This creature deals damage equal to the total mana value of ",
            r"other permanents you control to each opponent\."
        ),
        &normalize_space(py, text)?,
    )? {
        let effect = call(
            py,
            "quorune.rules.fixed_dual_damage",
            "other_permanent_mana_value_damage_effect",
            (),
            None,
        )?;
        return Ok(Some(result(
            py,
            "other-controlled-permanent-mana-value-damage-v1",
            &[effect],
            py.None().into_bound(py),
            &["cr-120-damage", SCALAR_MECHANIC],
        )?));
    }
    let source = fields!(py, "source_name" => source_name, "compile_fixed" => input.fixed);
    let text_value = string(py, text);
    let commander = call(
        py,
        "quorune.compiler.commander_cast_quantity_templates",
        "commander_cast_scalar_template",
        (text_value.clone(),),
        Some(&source),
    )?;
    if let Some(commander) = optional(commander) {
        return Ok(Some(commander));
    }
    source.set_item("event", event)?;
    source.set_item("source_event", source_event)?;
    source.set_item("compile_scalar", input.recursive)?;
    let counter = call(
        py,
        "quorune.compiler.source_counter_modifiers",
        "source_counter_modifier_template",
        (text_value.clone(),),
        Some(&source),
    )?;
    if let Some(counter) = optional(counter) {
        return Ok(Some(counter));
    }
    source.del_item("compile_scalar")?;
    source.set_item("compile_inner", input.recursive)?;
    let cleanup = call(
        py,
        "quorune.compiler.created_token_cleanup_templates",
        "scalar_created_token_cleanup_template",
        (text_value,),
        Some(&source),
    )?;
    if let Some(cleanup) = optional(cleanup) {
        return Ok(Some(cleanup));
    }

    let normalized = normalize_scalar_text(rules, text, source_name, event)?;
    let Some(parsed) = parse_amount(rules, &normalized, event, source_event, input.host)? else {
        return Ok(None);
    };
    let canonical = Py::new(
        py,
        CanonicalFixedCompiler {
            compile_fixed: input.fixed.clone().unbind(),
            source_event,
        },
    )?;
    let counter_targets = event == Some("spell.cast")
        && rules.is_full(r"that spell['’]s mana value", &parsed.quantity)?;
    let args = fields!(py, "source_name" => source_name, "compile_fixed" => canonical.bind(py), "cast_x_available" => true,
                       "cast_event_counter_targets" => counter_targets);
    let fixed = call(
        py,
        DECLARED_AMOUNTS,
        "declared_effect_amount_template",
        (&parsed.body,),
        Some(&args),
    )?;
    if fixed.is_none() {
        return Ok(None);
    }
    let producer = match &parsed.producer {
        Some(producer) => Some(producer.clone()),
        None => amount_producer(
            rules,
            &parsed,
            &fixed,
            source_name,
            event,
            source_event,
            input.host,
        )?,
    };
    let Some(producer) = producer else {
        if parsed.quantity.is_empty() {
            return Ok(None);
        }
        let args = fields!(py, "source_name" => source_name, "compile_fixed" => canonical.bind(py));
        let fallback = call(
            py,
            "quorune.compiler.public_query_effect_amounts",
            "public_query_effect_amount_template",
            (&normalized,),
            Some(&args),
        )?;
        return Ok(optional(fallback));
    };
    let binding = scalar_binding(py, &normalized, parsed.source_definition)?;
    let effects: Vec<_> = fixed
        .get_item(1)?
        .try_iter()?
        .map(|effect| project_declared_amount(&effect?, &producer, parsed.multiplier, &binding))
        .collect::<PyResult<_>>()?;
    let mut additions = vec![string(py, SCALAR_MECHANIC)];
    let producer_origin = producer.getattr("origin")?;
    if producer_origin.is(&origin(py, "TARGET_HAND_COUNT")?) {
        additions.push(attr(py, AMOUNT_MODEL, "TARGET_HAND_COUNT_MECHANIC")?);
    }
    if producer_origin.is(&origin(py, "CAST_SPELL_MANA_VALUE")?) {
        additions.push(attr(
            py,
            "quorune.cast_event_amounts",
            "CAST_MANA_VALUE_MECHANIC",
        )?);
    }
    let mechanics = merge_mechanics(py, &fixed.get_item(3)?, &additions, true)?;
    Ok(Some(tuple(
        py,
        &[
            fixed.get_item(0)?,
            tuple(py, &effects)?,
            fixed.get_item(2)?,
            mechanics,
        ],
    )?))
}

struct TriggerContext<'py> {
    event: String,
    variant: String,
    zone: Option<String>,
    condition: Value<'py>,
}

impl<'py> TriggerContext<'py> {
    fn new(binding: &Value<'py>) -> PyResult<Self> {
        let zone = binding.getattr("active_zone")?.extract()?;
        Ok(Self {
            event: binding.getattr("event")?.getattr("value")?.extract()?,
            variant: binding.getattr("variant")?.extract()?,
            zone,
            condition: binding.getattr("event_condition")?,
        })
    }

    fn is(&self, event: &str, variant: &str, zone: &str) -> bool {
        self.event == event && self.variant == variant && self.zone.as_deref() == Some(zone)
    }

    fn controller_end_step(&self) -> PyResult<bool> {
        if self.event != "step.begin" || self.zone.as_deref() != Some("battlefield") {
            return Ok(false);
        }
        truth(&call(
            self.condition.py(),
            "quorune.controller_creature_keyword_absence",
            "is_controller_end_step_schedule",
            (self.condition.clone(),),
            None,
        )?)
    }
}

fn fixed_effect<'py>(fixed: &Value<'py>, operation: &str) -> Optional<'py> {
    let effects = fixed.get_item(1)?;
    if fixed.get_item(0)?.is_none() || !fixed.get_item(2)?.is_none() || effects.len()? != 1 {
        return Ok(None);
    }
    let effect = effects.get_item(0)?;
    Ok(get(&effect, "op")?.eq(operation)?.then_some(effect))
}

fn token_quantity_output<'py>(
    compiled: &Value<'py>,
    token: &Value<'py>,
    amount: Value<'py>,
    template: Option<&str>,
    additional: &[Value<'py>],
) -> Optional<'py> {
    let py = compiled.py();
    let template = match template {
        Some(template) => string(py, template),
        None => compiled.get_item(0)?,
    };
    let token = with_value(token, "quantity", amount)?;
    let mut mechanics = vec![string(py, SCALAR_MECHANIC)];
    mechanics.extend_from_slice(additional);
    let mechanics = merge_mechanics(py, &compiled.get_item(3)?, &mechanics, false)?;
    Ok(Some(tuple(
        py,
        &[
            template,
            tuple(py, &[token])?,
            py.None().into_bound(py),
            mechanics,
        ],
    )?))
}

fn counted_end_step<'py>(
    rules: &Workset<'py>,
    text: &str,
    context: &TriggerContext<'py>,
    fixed: &Value<'py>,
) -> Optional<'py> {
    let py = rules.py;
    if !context.controller_end_step()? {
        return Ok(None);
    }
    let normalized = normalize_space(py, text)?;
    if rules.is_full(
        concat!(
            r"Create a number of Food tokens equal to the number of nontoken creatures ",
            r"you had enter the battlefield under your control this turn\."
        ),
        &normalized,
    )? {
        let compiled = fixed.call1(("Create a Food token.",))?;
        let Some(effect) = fixed_effect(&compiled, "create_token")? else {
            return Ok(None);
        };
        let query = call(
            py,
            HISTORY_MODEL,
            "current_nontoken_creature_entry_query",
            (),
            None,
        )?;
        let amount = to_wire(&history_count_spec(py, query)?)?;
        return token_quantity_output(
            &compiled,
            &effect,
            amount,
            Some("fixed-food-from-nontoken-creature-entry-history-v1"),
            &[],
        );
    }
    let definition = r"(?P<definition>(?:a|an|one) [^.]+?)";
    let count = r"for each spell you(?:['\u2019]ve)? cast this turn";
    let capture = match rules.full(&format!(r"Create {definition} {count}[.]"), &normalized)? {
        Some(capture) => Some(capture),
        None => rules.full(&format!(r"{count}, create {definition}[.]"), &normalized)?,
    };
    let Some(capture) = capture else {
        return Ok(None);
    };
    let compiled = fixed.call1((format!("Create {}.", group(&capture, "definition")?),))?;
    let Some(effect) = fixed_effect(&compiled, "create_token")? else {
        return Ok(None);
    };
    if !exact_fields(
        &effect,
        &["op", "controller", "name", "quantity", "characteristics"],
    )? || !effect.get_item("controller")?.eq("$controller")?
        || !exact_int(&effect.get_item("quantity")?, 1)?
    {
        return Ok(None);
    }
    let amount = to_wire(&history_spec(py, "spells_cast")?)?;
    token_quantity_output(&compiled, &effect, amount, None, &[])
}

fn opponent_thresholds<'py>(
    rules: &Workset<'py>,
    text: &str,
    context: &TriggerContext<'py>,
    fixed: &Value<'py>,
) -> Optional<'py> {
    let py = rules.py;
    if !context.is("step.begin", "each end step", "battlefield") || !rules.is_full(concat!(
        r"Draw a card for each opponent who drew two or more cards this turn, then ",
        r"create a Treasure token for each opponent who had two or more lands enter the battlefield under their control this turn[.]"),
        &normalize_space(py, text)?)? { return Ok(None) }
    let mut effects = Vec::new();
    let mut mechanics = vec![
        string(py, SCALAR_MECHANIC),
        attr(
            py,
            "quorune.rules.fixed_effect_clause_shapes",
            "FIXED_EFFECT_CLAUSE_SEQUENCE_MECHANIC",
        )?,
    ];
    for (clause, operation, field, land_entries) in [
        ("Draw a card.", "draw", "count", false),
        ("Create a Treasure token.", "create_token", "quantity", true),
    ] {
        let compiled = fixed.call1((clause,))?;
        let Some(effect) = fixed_effect(&compiled, operation)? else {
            return Ok(None);
        };
        let query = call(
            py,
            HISTORY_MODEL,
            "opponent_event_threshold_query",
            (),
            Some(&fields!(py, "land_entries" => land_entries)),
        )?;
        effects.push(with_value(
            &effect,
            field,
            to_wire(&history_count_spec(py, query)?)?,
        )?);
        mechanics.extend(values(&compiled.get_item(3)?)?);
    }
    Ok(Some(tuple(
        py,
        &[
            string(py, "end-step-opponent-draw-and-land-thresholds-v1"),
            tuple(py, &effects)?,
            py.None().into_bound(py),
            tuple(py, &mechanics)?,
        ],
    )?))
}

fn scalar_haste_wire(py: Python<'_>) -> PyResult<Value<'_>> {
    to_wire(&scalar_spec(
        py,
        "CAST_SPELL_MANA_VALUE",
        Some(&fields!(py, "characteristic" => "mana_value",
                                                                 "schema_version" => 8, "binding_id" => HASTE_MARKER)),
    )?)
}

fn has_scoped_haste_amount(
    rules: &Workset<'_>,
    amount: &Value<'_>,
    face_id: Option<&str>,
) -> PyResult<bool> {
    let py = rules.py;
    if !map(amount)? {
        return Ok(false);
    }
    let binding = get(amount, "binding_id")?;
    if !binding.get_type().is(&py.get_type::<PyString>()) {
        return Ok(false);
    }
    let binding: String = binding.extract()?;
    let Some(scope) = binding.strip_suffix(&format!(":{HASTE_MARKER}")) else {
        return Ok(false);
    };
    let Some(capture) = rules.captures(
        "fullmatch",
        r"(?P<face>.+):(?P=face):n[1-9][0-9]*",
        scope,
        false,
    )?
    else {
        return Ok(false);
    };
    if let Some(face) = face_id {
        if face != group(&capture, "face")? {
            return Ok(false);
        }
    }
    let expected = call(
        py,
        AMOUNT_MODEL,
        "scope_scalar_amount_bindings",
        (scalar_haste_wire(py)?, scope),
        None,
    )?;
    let read = attr(py, AMOUNT_MODEL, "ScalarEffectAmountSpec")?.getattr("from_dict")?;
    let equivalent = (|| read.call1((amount,))?.eq(read.call1((expected,))?))();
    match equivalent {
        Ok(value) => Ok(value),
        Err(error)
            if error.is_instance_of::<PyTypeError>(py)
                || error.is_instance_of::<PyValueError>(py) =>
        {
            Ok(false)
        }
        Err(error) => Err(error),
    }
}

fn controller_noncreature_cast_condition(py: Python<'_>) -> PyResult<Bound<'_, PyDict>> {
    let controller =
        fields!(py, "field" => "controller", "op" => "eq", "value" => "$source.controller");
    let creature = fields!(py, "field" => "types", "op" => "contains_any", "value" => PyList::new(py, ["creature"])?);
    Ok(fields!(py, "all" => PyList::new(py, [controller, fields!(py, "not" => creature)])?))
}

fn haste_from_cast_mana<'py>(
    rules: &Workset<'py>,
    text: &str,
    context: &TriggerContext<'py>,
    source_name: &str,
    fixed: &Value<'py>,
    condition: &Value<'py>,
) -> Optional<'py> {
    let py = rules.py;
    if context.event != "spell.cast" || context.zone.as_deref() != Some("battlefield") {
        return Ok(None);
    }
    if !context.condition.eq(condition)? {
        return Ok(None);
    }
    let Some(capture) = rules.full(
        concat!(
            r"(?P<creation>Create X [^.]+ creature tokens(?: with [^.]+)?), where X is ",
            r"(?:(?:(?:that|the) spell['’]s|its) mana value|the mana value of that spell)\. ",
            r"(?:They|Those tokens) gain haste until end of turn\.?"
        ),
        &normalize_space(py, text)?,
    )?
    else {
        return Ok(None);
    };
    let body = format!(
        "{}. They gain haste until end of turn.",
        group(&capture, "creation")?
    );
    let kwargs = fields!(py, "source_name" => source_name, "compile_fixed" => fixed, "cast_x_available" => true);
    let projected = call(
        py,
        DECLARED_AMOUNTS,
        "declared_effect_amount_template",
        (&body,),
        Some(&kwargs),
    )?;
    if projected.is_none()
        || !projected.get_item(2)?.is_none()
        || projected.get_item(1)?.len()? != 1
    {
        return Ok(None);
    }
    let effect = projected.get_item(1)?.get_item(0)?;
    let field: String = attr(
        py,
        "quorune.fixed_token_production",
        "CREATED_TOKEN_HASTE_FIELD",
    )?
    .extract()?;
    let amount = get(&effect, "quantity")?;
    if !get(&effect, "op")?.eq("create_token")?
        || !get(&effect, &field)?.eq(1)?
        || !map(&amount)?
        || !get(&amount, "kind")?.eq("cast_x_effect_amount")?
    {
        return Ok(None);
    }
    let mechanics = [attr(
        py,
        "quorune.cast_event_amounts",
        "CAST_MANA_VALUE_MECHANIC",
    )?];
    token_quantity_output(
        &projected,
        &effect,
        scalar_haste_wire(py)?,
        Some("cast-mana-value-created-token-haste-v1"),
        &mechanics,
    )
}

fn combat_source_power<'py>(
    rules: &Workset<'py>,
    text: &str,
    context: &TriggerContext<'py>,
    source_name: &str,
) -> Optional<'py> {
    const COUNTERS: &str = "quorune.counter_placement_sets";
    const TARGET_POWER: &str = "quorune.rules.target_creature_power_results";
    let py = rules.py;
    if !context.is("step.begin", "combat on your turn", "battlefield")
        || !context
            .condition
            .eq(attr(py, COUNTERS, "SOURCE_POWER_COMBAT_COUNTER_CONDITION")?)?
    {
        return Ok(None);
    }
    let text = trim(py, text)?;
    if rules.is_full(
        concat!(
            r"Another target creature you control gains haste and gets \+X/\+X until end of turn, ",
            r"where X is that creature['’]s power\."
        ),
        &text,
    )? {
        let name: String = attr(py, TARGET_POWER, "TARGET_POWER_HASTE_TEMPLATE")?.extract()?;
        let effect = call(py, TARGET_POWER, "target_power_haste_effect", (), None)?;
        let target = call(py, TARGET_POWER, "target_power_haste_schema", (), None)?;
        return Ok(Some(result(
            py,
            &name,
            &[effect],
            target,
            &[
                SCALAR_MECHANIC,
                "declared-effect-amount",
                "cr-115-targets",
                "cr-611-continuous-effects",
                "haste",
            ],
        )?));
    }
    let mut mechanics = vec!["cr-122-counters", "declared-effect-amount", SCALAR_MECHANIC];
    if rules.is_full(r"Put X \+1/\+1 counters on each creature you control, where X is this creature['’]s power\.?", &text)? {
        let effect = call(py, COUNTERS, "source_power_combat_counter_effect", (), None)?;
        return Ok(Some(result(py, "source-power-combat-creature-counter-set-v1", &[effect], py.None().into_bound(py), &mechanics)?));
    }
    let source = source_pattern(py, source_name)?;
    let with_haste = rules.is_full(&format!(concat!(r"Put X \+1/\+1 counters on another target creature you control, ",
        r"where X is (?:this creature|{})['’]s power\. That creature gains haste until end of turn\."), source), &text)?;
    if !with_haste
        && !rules.is_full(
            &format!(
                concat!(
                    r"Put a number of \+1/\+1 counters equal to ",
                    r"(?:this creature|{})['’]s power on another target creature you control\.?"
                ),
                source
            ),
            &text,
        )?
    {
        return Ok(None);
    }
    let target_mechanic: String =
        attr(py, COUNTERS, "SOURCE_POWER_COMBAT_TARGET_COUNTER_MECHANIC")?.extract()?;
    mechanics.extend(["cr-115-targets", &target_mechanic]);
    let mut effects = vec![call(
        py,
        COUNTERS,
        "source_power_combat_target_counter_effect",
        (),
        None,
    )?];
    let name = if with_haste {
        effects.push(call(
            py,
            COUNTERS,
            "source_power_combat_target_haste_effect",
            (),
            None,
        )?);
        mechanics.push("haste");
        "source-power-combat-target-counters-and-haste-v1"
    } else {
        "source-power-combat-creature-target-counters-v1"
    };
    let target = call(
        py,
        COUNTERS,
        "source_power_combat_counter_target_schema",
        (),
        None,
    )?;
    Ok(Some(result(py, name, &effects, target, &mechanics)?))
}

fn compile_trigger_scalar<'py>(
    rules: &Workset<'py>,
    text: &str,
    binding: &Value<'py>,
    source_name: &str,
    input: &CompilerInputs<'_, 'py>,
) -> Optional<'py> {
    let py = rules.py;
    let context = TriggerContext::new(binding)?;
    if let Some(haste) = haste_from_cast_mana(
        rules,
        text,
        &context,
        source_name,
        input.fixed,
        &input.host.get_item("cast_condition")?,
    )? {
        return Ok(Some(haste));
    }
    if let Some(threshold) = opponent_thresholds(rules, text, &context, input.fixed)? {
        return Ok(Some(threshold));
    }
    let destruction = call(
        py,
        "quorune.compiler.mana_value_destruction",
        "cast_mana_value_destruction_template",
        (binding.clone(), text),
        None,
    )?;
    if let Some(destruction) = optional(destruction) {
        return Ok(Some(destruction));
    }
    if let Some(tokens) = counted_end_step(rules, text, &context, input.fixed)? {
        return Ok(Some(tokens));
    }
    if let Some(counters) = combat_source_power(rules, text, &context, source_name)? {
        return Ok(Some(counters));
    }

    let arguments = [string(py, text)];
    let kwargs = fields!(py, "binding" => binding);
    let mut counted = call(
        py,
        "quorune.compiler.life_gain_counted_results",
        "life_gain_counted_counter_result",
        (arguments[0].clone(),),
        Some(&kwargs),
    )?;
    if !truth(&counted)? {
        counted = call(
            py,
            "quorune.compiler.life_gain_counted_results",
            "life_gain_counted_self_growth_result",
            (arguments[0].clone(),),
            Some(&kwargs),
        )?;
    }
    let mut text: String = if counted.is_none() {
        text.into()
    } else {
        counted.extract()?
    };
    let trimmed = trim(py, &text)?;
    if context.event == "damage.dealt.self"
        && context.variant == "source_combat_damage_player"
        && binding.getattr("body")?.eq(&text)?
    {
        if context.zone.as_deref() == Some("battlefield")
            && rules.is_full(r"Draw a card for each kind of counter on it\.?", &trimmed)?
        {
            let exact = call(
                py,
                "quorune.rules.source_counter_kind_draw",
                "source_combat_damage_to_player_condition_is_exact",
                (context.condition.clone(),),
                None,
            )?;
            if truth(&exact)? {
                let effect = call(
                    py,
                    "quorune.rules.source_counter_kind_draw",
                    "source_counter_kind_draw_effect",
                    (),
                    None,
                )?;
                return Ok(Some(result(
                    py,
                    "source-combat-counter-kind-draw-v1",
                    &[effect],
                    py.None().into_bound(py),
                    &[SCALAR_MECHANIC, "cr-121-drawing-a-card"],
                )?));
            }
        }
        let reward = if rules.is_full(r"You get that many \{E\}\s*\.?", &trimmed)? {
            Some((
                "combat-damage-controller-energy-v1",
                "combat_damage_energy_effect",
            ))
        } else if rules.is_full(r"They get that many poison counters\.", &trimmed)? {
            Some((
                "combat-damage-recipient-poison-v1",
                "combat_damage_poison_effect",
            ))
        } else {
            None
        };
        if let Some((name, rule)) = reward {
            let effect = call(
                py,
                "quorune.rules.event_player_result_shapes",
                rule,
                (),
                None,
            )?;
            return Ok(Some(result(
                py,
                name,
                &[effect],
                py.None().into_bound(py),
                &["cr-122-counters", SCALAR_MECHANIC],
            )?));
        }
    }
    if context.event == "spell.cast"
        && rules.is_full(
            r"You (?:gain|lose) life equal to its mana value\.?",
            &trimmed,
        )?
    {
        text = rules.sub(r"\bits mana value\b", "that spell's mana value", &text, 0)?;
    }
    if trimmed
        .to_ascii_lowercase()
        .contains("the power of the creature that died")
        && !context.is(
            "creature.dies",
            "creature:source_controller:including_source:any_object",
            "battlefield",
        )
    {
        return Ok(None);
    }
    let mut event = Some(context.event.as_str());
    if attr(
        py,
        "quorune.counter_placement_event_model",
        "COUNTER_PLACEMENT_EVENT",
    )?
    .eq(&context.event)?
    {
        let names_kind = call(
            py,
            "quorune.counter_placement_event_model",
            "counter_placement_condition_names_kind",
            (context.condition.clone(),),
            None,
        )?;
        if !truth(&names_kind)? {
            event = None
        }
    }
    let kwargs = fields!(py, "source_name" => source_name, "event" => event,
                         "source_event" => context.variant.starts_with("source_"), "compile_fixed" => input.fixed);
    Ok(optional(input.recursive.call((text,), Some(&kwargs))?))
}

fn operation_name(effect: &Value<'_>) -> PyResult<String> {
    let value = get(effect, "op")?;
    if !truth(&value)? {
        return Ok(String::new());
    }
    Ok(value.str()?.to_str()?.to_owned())
}

fn double_fixed_delta<'py>(spec: &Value<'py>, string_value: bool) -> PyResult<Value<'py>> {
    let coefficient = spec.getattr("coefficient")?;
    let fixed = coefficient.call_method1("__rmul__", (2,))?;
    if string_value {
        return Ok(fixed.str()?.into_any());
    }
    Ok(fixed)
}

fn removed_mechanics<'py>(
    py: Python<'py>,
    mechanics: &Value<'py>,
    removed: &[Value<'py>],
) -> PyResult<Value<'py>> {
    let original = py.import("builtins")?.getattr("set")?.call1((mechanics,))?;
    original.call_method1("difference", (PySet::new(py, removed)?,))
}

struct ShapeProjection<'a, 'py> {
    effects: &'a Value<'py>,
    mechanics: &'a Value<'py>,
    count: usize,
}

impl<'py> ShapeProjection<'_, 'py> {
    fn shared_counter_token(&self, effect: &Value<'py>) -> Optional<'py> {
        let py = effect.py();
        let amount = match call(
            py,
            "quorune.fixed_token_production",
            "distributed_source_counter_token_amount",
            (effect.clone(),),
            None,
        ) {
            Ok(amount) => amount,
            Err(error)
                if error.is_instance_of::<PyTypeError>(py)
                    || error.is_instance_of::<PyValueError>(py) =>
            {
                let reason = error.value(py).str()?.to_str()?.to_owned();
                return Err(query_amount_error(py, &reason));
            }
            Err(error) => return Err(error),
        };
        if amount.is_none() {
            return Ok(None);
        }
        if self.effects.len()? != 3 || !effect.is(&self.effects.get_item(1)?) {
            return Err(query_amount_error(
                py,
                "Shared counter results require their ordered placement and damage",
            ));
        }
        let placement = self.effects.get_item(0)?;
        let damage = self.effects.get_item(2)?;
        let groups = get(&damage, "groups")?;
        let model = "quorune.fixed_damage_set_model";
        let relation = attr(py, model, "PlayerDamageRelation")?.getattr("ALL")?;
        let group = to_wire(&call(py, model, "PlayerDamageGroup", (relation,), None)?)?;
        let tokens = effect.get_item("token")?;
        if !get(&placement, "op")?.eq("place_counters")?
            || !get(&placement, "card")?.eq("$source.zone_object")?
            || !get(&placement, "counter")?.eq(amount.getattr("counter_name")?)?
            || !get(&damage, "op")?.eq("damage_fixed_set")?
            || !get(&damage, "source")?.eq("$source")?
            || !sequence(&groups)
            || groups.len()? != 1
            || !groups.get_item(0)?.eq(group)?
            || !get(&damage, "amount")?.eq(tokens.get_item("quantity")?)?
        {
            return Err(query_amount_error(
                py,
                "Token creation and damage must share their original source counter count",
            ));
        }
        let record = dict_copy(&tokens)?;
        record.set_item("quantity", 2)?;
        Ok(Some(with_value(effect, "token", record.into_any())?))
    }

    fn graveyard_life_slot(&self, operation: &str, path: &[String]) -> PyResult<bool> {
        if operation == "life" && path == ["delta"] {
            return Ok(true);
        }
        if operation != "lose_life" || path != ["amount"] || self.effects.len()? != 2 {
            return Ok(false);
        }
        let first = self.effects.get_item(0)?;
        let second = self.effects.get_item(1)?;
        let reanimate = fields!(first.py(), "op" => "reanimate", "card" => "$target.0", "controller" => "$controller", "tapped" => false);
        Ok(dict_copy(&first)?.eq(reanimate)?
            && exact_fields(&second, &["op", "player", "amount"])?
            && second.get_item("op")?.eq("lose_life")?
            && second.get_item("player")?.eq("$controller")?)
    }

    fn is_paid_discard_slot(
        &self,
        operation: &str,
        path: &[String],
        spec: &Value<'py>,
    ) -> PyResult<bool> {
        let py = spec.py();
        if operation != "choose_cards_apnap"
            || path != ["count"]
            || self.effects.len()? != 2
            || !spec
                .getattr("origin")?
                .is(&origin(py, "PAID_ACTIVATION_CREATURE")?)
            || !spec.getattr("characteristic")?.eq("power")?
            || !spec.getattr("coefficient")?.eq(1)?
        {
            return Ok(false);
        }
        let draw = self.effects.get_item(0)?;
        let discard = self.effects.get_item(1)?;
        if !get(&draw, "op")?.eq("draw")?
            || !get(&draw, "player")?.eq("$controller")?
            || !get(&discard, "op")?.eq("choose_cards_apnap")?
            || !get(&discard, "then")?.eq("discard")?
            || !get(&discard, "zone")?.eq("hand")?
            || !get(&discard, "actor")?.eq("$controller")?
            || !get(&discard, "players")?.eq(PyList::new(py, ["$controller"])?)?
            || !self.mechanics.contains(attr(
                py,
                "quorune.activation_paid_characteristic_model",
                "ACTIVATION_PAID_STAT_MECHANIC",
            )?)?
        {
            return Ok(false);
        }
        let draw_count = get(&draw, "count")?;
        if !map(&draw_count)? || !get(&draw_count, "kind")?.eq("scalar_effect_amount")? {
            return Ok(false);
        }
        let paid = attr(py, AMOUNT_MODEL, "ScalarEffectAmountSpec")?
            .call_method1("from_dict", (draw_count,))?;
        Ok(paid
            .getattr("origin")?
            .is(&origin(py, "PAID_ACTIVATION_CREATURE")?)
            && paid.getattr("characteristic")?.eq("toughness")?
            && paid.getattr("coefficient")?.eq(1)?)
    }

    fn fixed_scalar(
        &mut self,
        value: &Value<'py>,
        operation: &str,
        path: &[String],
    ) -> PyResult<Value<'py>> {
        let py = value.py();
        let spec = attr(py, AMOUNT_MODEL, "ScalarEffectAmountSpec")?
            .call_method1("from_dict", (value,))?;
        let role = spec.getattr("origin")?;
        let aggregate = spec.getattr("aggregate")?;
        let rejection = if role.is(&origin(py, "UPKEEP_HAND_DIFFERENCE")?) {
            let mechanic = attr(
                py,
                "quorune.rules.scheduled_player_shapes",
                "SCHEDULED_PLAYER_MECHANIC",
            )?;
            (!self.mechanics.contains(mechanic)?
                || !((operation == "damage" && path == ["amount"])
                    || (operation == "life" && path == ["delta"])))
            .then_some("Upkeep hand difference requires its scheduled damage or life slot")
        } else if role.is(&origin(py, "TARGET_GRAVEYARD_MANA_VALUE")?) {
            (!self.graveyard_life_slot(operation, path)?)
                .then_some("Graveyard-target mana value requires its exact life-result slot")
        } else if role.is(&origin(py, "PAID_SACRIFICE_MANA_VALUE")?) {
            let mechanic = attr(py, AMOUNT_MODEL, "PAID_SACRIFICE_MANA_VALUE_MECHANIC")?;
            let owns_slot = match operation {
                "draw" => path == ["count"],
                "life" => path == ["delta"],
                "place_counters" | "mana" => path == ["amount"],
                "apply_source_characteristics_until_end_of_turn" => path == ["power"],
                _ => false,
            };
            (!self.mechanics.contains(mechanic)? || !owns_slot)
                .then_some("Paid sacrifice mana value is outside its closed result slots")
        } else if !aggregate.is_none() && aggregate.getattr("schema_version")?.eq(3)? {
            (operation != "damage_each_opponent"
                || path != ["amount"]
                || !self.mechanics.contains("cr-120-damage")?)
            .then_some("Other permanent mana value requires the complete opponent damage slot")
        } else if self.is_paid_discard_slot(operation, path, &spec)? {
            None
        } else {
            let kwargs = fields!(py, "cast_event_counter_targets" => role.is(&origin(py, "CAST_SPELL_MANA_VALUE")?));
            let path = PyTuple::new(py, path)?.into_any();
            let owned = call(
                py,
                DECLARED_AMOUNTS,
                "_result_slot",
                (operation, path),
                Some(&kwargs),
            )?;
            (!truth(&owned)?).then_some("Scalar amount is outside a result slot")
        };
        if let Some(reason) = rejection {
            return Err(query_amount_error(py, reason));
        }
        self.count += 1;
        let stat = path == ["characteristics", "power"] || path == ["characteristics", "toughness"];
        double_fixed_delta(&spec, stat)
    }

    fn project(
        &mut self,
        value: &Value<'py>,
        operation: &str,
        path: &[String],
    ) -> PyResult<Value<'py>> {
        let py = value.py();
        let _guard = RecursiveCall::enter(py, c" while projecting a scalar effect shape")?;
        if path.is_empty() && operation == "create_distributed_tokens" {
            if let Some(projected) = self.shared_counter_token(value)? {
                self.count += 1;
                return Ok(projected);
            }
        }
        let mapping = map(value)?;
        if mapping {
            let operation_field = get(value, "op")?;
            if operation_field.eq("mana")?
                && map(&get(value, "amount")?)?
                && !exact_fields(value, &["op", "player", "color", "amount", "source"])?
            {
                return Err(query_amount_error(
                    py,
                    "A scalar mana result requires an unrestricted single color",
                ));
            }
            if operation_field.eq("offer_optional_effect")? {
                let children = get(value, "effects")?;
                if !exact_fields(value, &["op", "player", "effects"])?
                    || !get(value, "player")?.eq("$controller")?
                    || !sequence(&children)
                    || children.len()? != 1
                    || !map(&children.get_item(0)?)?
                {
                    return Err(query_amount_error(
                        py,
                        "Scalar optional results require one closed controller child",
                    ));
                }
                let child = children.get_item(0)?;
                let result = self.project(&child, &operation_name(&child)?, &[])?;
                return with_value(
                    value,
                    "effects",
                    children.get_type().call1((PyList::new(py, [result])?,))?,
                );
            }
            if get(value, "kind")?.eq("scalar_effect_amount")? {
                return self.fixed_scalar(value, operation, path);
            }
        }
        project_children(value, mapping, |child, key| {
            if let Some(key) = key {
                let mut child_path = path.to_vec();
                child_path.push(key.extract()?);
                self.project(child, operation, &child_path)
            } else {
                self.project(child, operation, path)
            }
        })
    }
}

/// Use the incumbent fixed-pair shape for structural checks only. The
/// program keeps the actual v3 combination and its typed payment amount.
fn project_paid_mana_choice<'py>(effect: &Value<'py>, mechanics: &Value<'py>) -> Optional<'py> {
    let py = effect.py();
    if !get(effect, "op")?.eq("choose_mana")?
        || !exact_int(&get(effect, "schema_version")?, 3)?
        || !get(effect, "player")?.eq("$controller")?
        || !get(effect, "source")?.eq("$source")?
        || !mechanics.contains("fixed-resolution-mana")?
        || !mechanics.contains("variable-resolution-mana-choice")?
        || !mechanics.contains(SCALAR_MECHANIC)?
        || !mechanics.contains("paid-sacrifice-mana-value")?
    {
        return Ok(None);
    }
    let choice = match attr(
        py,
        "quorune.variable_resolution_mana_model",
        "VariableResolutionManaChoiceSpec",
    )?
    .call_method1("from_effect", (effect,))
    {
        Ok(choice) => choice,
        Err(error)
            if error.is_instance_of::<PyValueError>(py)
                || error.is_instance_of::<PyTypeError>(py) =>
        {
            return Ok(None);
        }
        Err(error) => return Err(error),
    };
    if !choice.getattr("selection")?.eq("combination")?
        || !choice.getattr("colors")?.eq(("B", "R"))?
    {
        return Ok(None);
    }
    let amount = choice.getattr("amount")?;
    if !get(&amount, "origin")?.eq("paid_sacrifice_mana_value")?
        || !get(&amount, "characteristic")?.eq("mana_value")?
        || !exact_int(&get(&amount, "schema_version")?, 12)?
        || !exact_int(&get(&amount, "coefficient")?, 1)?
    {
        return Ok(None);
    }
    Ok(Some(
        call(
            py,
            "quorune.resolution_mana_model",
            "ResolutionManaChoiceSpec",
            ("one_color", 1, ("B", "R")),
            None,
        )?
        .call_method0("effect")?,
    ))
}

fn project_shape<'py>(
    py: Python<'py>,
    effects: &Value<'py>,
    mechanics: &Value<'py>,
) -> Optional<'py> {
    if effects.len()? == 1
        && let Some(fixed) = project_paid_mana_choice(&effects.get_item(0)?, mechanics)?
    {
        return Ok(Some(tuple(
            py,
            &[
                tuple(py, &[fixed])?,
                removed_mechanics(
                    py,
                    mechanics,
                    &[
                        string(py, SCALAR_MECHANIC),
                        string(py, "paid-sacrifice-mana-value"),
                        string(py, "variable-resolution-mana-choice"),
                    ],
                )?,
            ],
        )?));
    }
    let death_counter = "quorune.rules.source_death_legendary_counters";
    let standard_removals = [
        string(py, SCALAR_MECHANIC),
        string(py, "declared-effect-amount"),
    ];
    if mechanics.contains(attr(py, death_counter, "MECHANIC")?)? {
        if effects.len()? != 1 {
            return Ok(None);
        }
        let fixed = call(
            py,
            death_counter,
            "source_death_legendary_counter_projection",
            (effects.get_item(0)?,),
            None,
        )?;
        return if fixed.is_none() {
            Ok(None)
        } else {
            Ok(Some(tuple(
                py,
                &[
                    tuple(py, &[fixed])?,
                    removed_mechanics(py, mechanics, &standard_removals)?,
                ],
            )?))
        };
    }
    let placement = "quorune.counter_placement_sets";
    let uses_counter_set = attr(py, placement, "uses_source_power_combat_counter_set")?;
    for effect in effects.try_iter()? {
        if truth(&uses_counter_set.call1((effect?,))?)? {
            let fixed = match call(
                py,
                placement,
                "source_power_combat_counter_sequence_projection",
                (effects.clone(),),
                None,
            ) {
                Ok(fixed) => fixed,
                Err(error)
                    if error.is_instance_of::<PyTypeError>(py)
                        || error.is_instance_of::<PyValueError>(py) =>
                {
                    return Ok(None);
                }
                Err(error) => return Err(error),
            };
            return Ok(Some(tuple(
                py,
                &[fixed, removed_mechanics(py, mechanics, &standard_removals)?],
            )?));
        }
    }
    if effects.len()? == 1 && get(&effects.get_item(0)?, "op")?.eq("place_player_counters")? {
        let fixed = match call(
            py,
            "quorune.rules.event_player_result_shapes",
            "combat_damage_energy_fixed_projection",
            (effects.get_item(0)?,),
            None,
        ) {
            Ok(fixed) => fixed,
            Err(error) if error.is_instance_of::<PyValueError>(py) => return Ok(None),
            Err(error) => return Err(error),
        };
        if !fixed.is_none() {
            return Ok(Some(tuple(
                py,
                &[
                    tuple(py, &[fixed])?,
                    removed_mechanics(py, mechanics, &standard_removals[..1])?,
                ],
            )?));
        }
    }
    let mut projection = ShapeProjection {
        effects,
        mechanics,
        count: 0,
    };
    let fixed: PyResult<Vec<_>> = effects
        .try_iter()?
        .map(|effect| {
            let effect = effect?;
            projection.project(&effect, &operation_name(&effect)?, &[])
        })
        .collect();
    let fixed = match fixed {
        Ok(fixed) => fixed,
        Err(error) if error.matches(py, attr(py, QUERY_AMOUNT, "PublicQueryAmountError")?)? => {
            return Ok(None);
        }
        Err(error) => return Err(error),
    };
    if projection.count == 0 {
        return Ok(None);
    }
    let mut removed = Vec::from(standard_removals);
    for (module, field) in [
        (AMOUNT_MODEL, "TARGET_HAND_COUNT_MECHANIC"),
        (
            "quorune.multikicker_result_amounts",
            "MULTIKICKER_AMOUNT_MECHANIC",
        ),
        ("quorune.mana_spent_amounts", "MANA_COLOR_AMOUNT_MECHANIC"),
        ("quorune.cast_event_amounts", "CAST_MANA_VALUE_MECHANIC"),
        (AMOUNT_MODEL, "PAID_SACRIFICE_STAT_MECHANIC"),
        (AMOUNT_MODEL, "PAID_SACRIFICE_MANA_VALUE_MECHANIC"),
        (
            "quorune.activation_paid_characteristic_model",
            "ACTIVATION_PAID_STAT_MECHANIC",
        ),
    ] {
        removed.push(attr(py, module, field)?);
    }
    Ok(Some(tuple(
        py,
        &[
            tuple(py, &fixed)?,
            removed_mechanics(py, mechanics, &removed)?,
        ],
    )?))
}

#[pyclass]
struct SourceScalarCompiler {
    compile_fixed: Py<PyAny>,
    recursive: Py<PyAny>,
    source_name: String,
    event: Option<String>,
}

#[pymethods]
impl SourceScalarCompiler {
    fn __call__<'py>(&self, py: Python<'py>, body: &str) -> PyResult<Value<'py>> {
        let kwargs = fields!(py, "source_name" => &self.source_name, "event" => self.event.as_deref(),
                             "source_event" => true, "compile_fixed" => self.compile_fixed.bind(py));
        let value = self.recursive.bind(py).call((body,), Some(&kwargs))?;
        if truth(&value)? {
            return Ok(value);
        }
        tuple(
            py,
            &[
                py.None().into_bound(py),
                tuple(py, &[])?,
                py.None().into_bound(py),
                tuple(py, &[])?,
            ],
        )
    }
}

#[pyclass]
pub(crate) struct ScalarEffectAmountCompiler;

#[pymethods]
impl ScalarEffectAmountCompiler {
    #[staticmethod]
    fn paid_creature_toughness_food_text(text: &str) -> bool {
        text.eq_ignore_ascii_case(concat!(
            "Create a Food token. If the sacrificed creature's toughness was 4 or greater, ",
            "create two Food tokens instead."
        ))
    }

    #[staticmethod]
    fn history_terms(py: Python<'_>) -> PyResult<Bound<'_, PyDict>> {
        let terms = PyDict::new(py);
        for (text, fact) in HISTORY {
            terms.set_item(text, fact)?
        }
        Ok(terms)
    }

    #[staticmethod]
    fn amount_events(py: Python<'_>) -> PyResult<Bound<'_, PySet>> {
        let events = PySet::new(
            py,
            [
                "life.gained",
                "damage.dealt",
                "damage.dealt.self",
                "combat.damage.player",
                "damage.received",
                "combat.damage.received",
            ],
        )?;
        events.add(attr(
            py,
            "quorune.counter_placement_event_model",
            "COUNTER_PLACEMENT_EVENT",
        )?)?;
        Ok(events)
    }

    #[staticmethod]
    fn controller_noncreature_cast_condition(py: Python<'_>) -> PyResult<Bound<'_, PyDict>> {
        controller_noncreature_cast_condition(py)
    }

    #[staticmethod]
    #[pyo3(signature=(value, source_name, body, schema, event, source_event))]
    fn characteristic<'py>(
        py: Python<'py>,
        value: &str,
        source_name: &str,
        body: &str,
        schema: &Value<'py>,
        event: Option<&str>,
        source_event: bool,
    ) -> Optional<'py> {
        characteristic(
            &Workset::new(py)?,
            value,
            source_name,
            body,
            schema,
            event,
            source_event,
        )
    }

    #[staticmethod]
    fn matches_other_cast_mana_damage(
        py: Python<'_>,
        quantity: &str,
        body: &str,
        source_name: &str,
    ) -> PyResult<bool> {
        Ok(fold(py, quantity)?.replace('’', "'")
            == "the total mana value of other spells you've cast this turn"
            && Workset::new(py)?.is_full(
                &format!(
                    r"{} deals X damage to each creature your opponents control\.?",
                    source_pattern(py, source_name)?
                ),
                body,
            )?)
    }

    #[staticmethod]
    fn cast_mana_value_haste_amount(py: Python<'_>) -> PyResult<Value<'_>> {
        scalar_haste_wire(py)
    }

    #[staticmethod]
    #[pyo3(signature=(value, face_id=None))]
    fn is_scoped_cast_mana_value_haste_amount(
        value: &Value<'_>,
        face_id: Option<&str>,
    ) -> PyResult<bool> {
        has_scoped_haste_amount(&Workset::new(value.py())?, value, face_id)
    }

    #[staticmethod]
    fn scalar_amount_shape_context<'py>(
        effects: &Value<'py>,
        mechanics: &Value<'py>,
    ) -> Optional<'py> {
        project_shape(effects.py(), effects, mechanics)
    }

    #[staticmethod]
    #[pyo3(signature=(text, source_name, fixed, event, source_event, recursive, host))]
    fn scalar_effect_amount_template<'py>(
        py: Python<'py>,
        text: &str,
        source_name: &str,
        fixed: &Value<'py>,
        event: Option<&str>,
        source_event: bool,
        recursive: &Value<'py>,
        host: &Value<'py>,
    ) -> Optional<'py> {
        let input = CompilerInputs {
            fixed,
            recursive,
            host,
        };
        compile_scalar(
            &Workset::new(py)?,
            text,
            source_name,
            event,
            source_event,
            &input,
        )
    }

    #[staticmethod]
    fn trigger_scalar_effect_amount_template<'py>(
        py: Python<'py>,
        text: &str,
        binding: &Value<'py>,
        source_name: &str,
        fixed: &Value<'py>,
        recursive: &Value<'py>,
        host: &Value<'py>,
    ) -> Optional<'py> {
        let input = CompilerInputs {
            fixed,
            recursive,
            host,
        };
        compile_trigger_scalar(&Workset::new(py)?, text, binding, source_name, &input)
    }

    #[staticmethod]
    #[pyo3(signature=(text, source_name, event, fixed, recursive))]
    fn source_scalar_effect_amount_template<'py>(
        py: Python<'py>,
        text: &str,
        source_name: &str,
        event: Option<&str>,
        fixed: &Value<'py>,
        recursive: &Value<'py>,
    ) -> Optional<'py> {
        let kwargs = fields!(py, "source_name" => source_name, "event" => event, "source_event" => true, "compile_fixed" => fixed);
        let direct = recursive.call((text,), Some(&kwargs))?;
        if let Some(direct) = optional(direct) {
            return Ok(Some(direct));
        }
        let fallback = Py::new(
            py,
            SourceScalarCompiler {
                compile_fixed: fixed.clone().unbind(),
                recursive: recursive.clone().unbind(),
                source_name: source_name.into(),
                event: event.map(str::to_owned),
            },
        )?;
        let kwargs = fields!(py, "compile_effect" => fallback.bind(py));
        let optional_result = call(
            py,
            "quorune.compiler.optional_effect_templates",
            "fixed_optional_effect_template",
            (text,),
            Some(&kwargs),
        )?;
        if optional_result.is_none() {
            return Ok(None);
        }
        Ok(Some(optional_result.call_method0("compiled")?))
    }
}
