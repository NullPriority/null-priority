//! Compiler routing and condition wire for public zone-event subscriptions.

use pyo3::exceptions::{PyAttributeError, PyNameError};
use pyo3::prelude::*;
use pyo3::types::{PyDict, PyList, PyString, PyTuple};

const QUALIFIED: &str = "trigger.event.qualified_zone_change";
const COUNTER_QUALIFIED: &str = "trigger.event.counter_qualified_zone_change";
const QUALIFIED_VARIANT: &str = "qualified_public_zone_query";
const ATTACHED_PLAYER_VARIANT: &str = "attached_player_controls_entering_creature";
const EVENT_MECHANIC: &str = "trigger-event-normalized-zone-change";
const ZONE_TEMPLATE: &str = "fixed-counter-public-zone-trigger-v1";
const NONCREATURE_RETURN: &str =
    "Whenever a noncreature permanent is returned to hand, (?P<body>draw a card\\.)";
const ALL_GRAVEYARD_PERMANENT_ENTRY: &str =
    "Whenever this creature or another permanent enters from a graveyard, (?P<body>draw a card\\.)";
const BATTLEFIELD_EXILE: &str = "Whenever a creature is exiled from the battlefield, (?P<body>.+)";
const ATTACHED_PLAYER_ENTRY: &str =
    "Whenever a creature enchanted player controls enters, (?P<body>.+)";
const HISTORIC_ENTRY: &str = "Whenever (?P<source>.+?) or another nontoken historic permanent you control enters, (?P<body>.+)";
const ZONE_EVENT: &str = concat!(
    r"^(?:When|Whenever) (?P<subject>.+?) ",
    r"(?P<verb>enters(?: from your graveyard)?|dies|leaves the battlefield|",
    r"is put into (?:a|your) graveyard from the battlefield), (?P<body>.+)$",
);
const STATE_NAMES: [&str; 7] = [
    "tapped",
    "attacking",
    "blocking",
    "enchanted",
    "equipped",
    "modified",
    "monstrous",
];
const SUBJECT_STATE: &str = concat!(
    r"(?P<head>(?:another )?target) ",
    r"(?P<state>equipped|enchanted|modified|attacking|blocking|monstrous) (?P<body>creature.+|creature)",
);
const SUBJECT_TOKEN: &str = r"(?P<head>(?:another )?target) (?P<token>nontoken|token) (?P<body>.+)";
const SUBJECT_RELATION: &str = r"(?P<head>.+?) (?P<relation>you control|you don't control|an opponent controls)(?P<tail> with .+| without .+)";
const OPPONENTS_CONTROL: &str = r"(?P<query>.+) your opponents control";
const SOURCE_UNION: &str = r"(?P<self>.+?) or another (?P<other>.+)";
const PUBLIC_SELF: &str = r"this (?:artifact|creature|enchantment|land|permanent)";
const SUBJECT_ARTICLE: &str = r"(?P<article>a|an|another) (?P<query>.+)";
const IGNORE_CASE: i32 = 2;

type Object<'py> = Bound<'py, PyAny>;
type Clause<'py> = Bound<'py, PyDict>;
type Query<'py> = (Object<'py>, Option<bool>);

struct Host<'a, 'py>(&'a Bound<'py, PyDict>);

impl<'py> Host<'_, 'py> {
    fn py(&self) -> Python<'py> {
        self.0.py()
    }

    fn get(&self, name: &str) -> PyResult<Object<'py>> {
        self.0
            .get_item(name)?
            .ok_or_else(|| PyNameError::new_err(format!("name '{name}' is not defined")))
    }

    fn fullmatch(
        &self,
        pattern: &str,
        text: impl IntoPyObject<'py>,
    ) -> PyResult<Option<Object<'py>>> {
        let matched = self
            .get("_regex_fullmatch")?
            .call1((pattern, text, IGNORE_CASE))?;
        Ok((!matched.is_none()).then_some(matched))
    }

    fn binding(
        &self,
        event: &str,
        variant: &str,
        body: Object<'py>,
        template: &str,
        condition: Option<Clause<'py>>,
        capabilities: &[&str],
    ) -> PyResult<Object<'py>> {
        let args = PyDict::new(self.py());
        args.set_item("event", event)?;
        args.set_item("variant", variant)?;
        args.set_item("body", body)?;
        args.set_item("template_id", template)?;
        args.set_item("mechanic", EVENT_MECHANIC)?;
        args.set_item("condition", condition)?;
        args.set_item("capabilities", PyTuple::new(self.py(), capabilities)?)?;
        self.get("FixedPublicEventBindingSpec")?
            .call((), Some(&args))
    }
}

fn field<'py>(
    py: Python<'py>,
    name: &str,
    op: &str,
    value: impl IntoPyObject<'py>,
) -> PyResult<Clause<'py>> {
    let clause = PyDict::new(py);
    clause.set_item("field", name)?;
    clause.set_item("op", op)?;
    clause.set_item("value", value)?;
    Ok(clause)
}

fn keyed<'py>(py: Python<'py>, name: &str, value: impl IntoPyObject<'py>) -> PyResult<Clause<'py>> {
    let clause = PyDict::new(py);
    clause.set_item(name, value)?;
    Ok(clause)
}

fn junction<'py>(py: Python<'py>, name: &str, clauses: Vec<Clause<'py>>) -> PyResult<Clause<'py>> {
    keyed(py, name, PyList::new(py, clauses)?)
}

fn all<'py>(py: Python<'py>, mut clauses: Vec<Clause<'py>>) -> PyResult<Option<Clause<'py>>> {
    match clauses.len() {
        0 => Ok(None),
        1 => Ok(clauses.pop()),
        _ => Ok(Some(junction(py, "all", clauses)?)),
    }
}

fn group_text(matched: &Object<'_>, name: &str) -> PyResult<String> {
    matched.get_item(name)?.extract()
}

fn lowercase(value: &Object<'_>) -> PyResult<String> {
    value.call_method0("casefold")?.extract()
}

fn prefixed_subject(matched: &Object<'_>) -> PyResult<String> {
    Ok(format!(
        "{} {}",
        group_text(matched, "head")?,
        group_text(matched, "body")?
    ))
}

fn subject_query<'py>(
    host: &Host<'_, 'py>,
    target: &Object<'py>,
    allow_event_state: bool,
) -> PyResult<Option<Query<'py>>> {
    let state = if allow_event_state {
        host.fullmatch(SUBJECT_STATE, target)?
    } else {
        None
    };
    let mut target = if let Some(state) = &state {
        PyString::new(host.py(), &prefixed_subject(state)?).into_any()
    } else {
        target.clone()
    };
    let token = host.fullmatch(SUBJECT_TOKEN, &target)?;
    if let Some(token) = &token {
        target = PyString::new(host.py(), &prefixed_subject(token)?).into_any();
    }
    let parser = host.get("direct_permanent_target_spec")?;
    let mut spec = parser.call1((&target,))?;
    if spec.is_none()
        && let Some(relation) = host.fullmatch(SUBJECT_RELATION, &target)?
    {
        spec = parser.call1((format!(
            "{}{} {}",
            group_text(&relation, "head")?,
            group_text(&relation, "tail")?,
            group_text(&relation, "relation")?
        ),))?;
    }
    if spec.is_none() || token.is_some() && !spec.getattr("token")?.is_none() {
        return Ok(None);
    }
    if let Some(state) = state {
        if !spec.getattr("state_predicate")?.is_none() || !spec.getattr("combat_state")?.is_none() {
            return Ok(None);
        }
        let options = PyDict::new(host.py());
        options.set_item(lowercase(&state.get_item("state")?)?, true)?;
        let predicate = host
            .get("PermanentStatePredicateSpec")?
            .call((), Some(&options))?;
        spec = host
            .get("QualifiedZoneStateSubject")?
            .call1((spec, predicate))?;
    }
    let token = token
        .map(|value| lowercase(&value.get_item("token")?).map(|name| name == "token"))
        .transpose()?;
    Ok(Some((spec, token)))
}

fn optional_iterable<'py>(object: &Object<'py>, name: &str) -> PyResult<Object<'py>> {
    match object.getattr(name) {
        Ok(value) => Ok(value),
        Err(error) if error.is_instance_of::<PyAttributeError>(object.py()) => {
            Ok(PyTuple::empty(object.py()).into_any())
        }
        Err(error) => Err(error),
    }
}

fn array<'py>(object: &Object<'py>) -> PyResult<Bound<'py, PyList>> {
    let row = PyList::empty(object.py());
    for value in object.try_iter()? {
        row.append(value?)?;
    }
    Ok(row)
}

fn state_facts<'py>(state: &Object<'py>) -> PyResult<Vec<(&'static str, Object<'py>)>> {
    let mut facts = Vec::new();
    for name in STATE_NAMES {
        let value = state.getattr(name)?;
        if !value.is_none() {
            facts.push((name, value));
        }
    }
    Ok(facts)
}

fn subject_condition<'py>(
    host: &Host<'_, 'py>,
    spec: &Object<'py>,
) -> PyResult<Option<Clause<'py>>> {
    let py = host.py();
    let mut clauses = Vec::new();
    for prefix in ["types", "subtypes", "supertypes", "colors", "keywords"] {
        let any = optional_iterable(spec, &format!("{prefix}_any"))?;
        let all = optional_iterable(spec, &format!("{prefix}_all"))?;
        let none = optional_iterable(spec, &format!("{prefix}_none"))?;
        if any.is_truthy()? {
            clauses.push(field(py, prefix, "contains_any", array(&any)?)?);
        }
        for value in all.try_iter()? {
            clauses.push(field(
                py,
                prefix,
                "contains_any",
                PyList::new(py, [value?])?,
            )?);
        }
        if none.is_truthy()? {
            clauses.push(keyed(
                py,
                "not",
                field(py, prefix, "contains_any", array(&none)?)?,
            )?);
        }
    }
    let colorless = spec.getattr("colorless")?;
    if !colorless.is_none() {
        let empty = field(py, "colors", "eq", PyList::empty(py))?;
        clauses.push(if colorless.is_truthy()? {
            empty
        } else {
            keyed(py, "not", empty)?
        });
    }
    let token = spec.getattr("token")?;
    if !token.is_none() {
        clauses.push(field(py, "token", "eq", token)?);
    }
    let controller = spec.getattr("controller_relation")?;
    if !controller.eq("any")? {
        clauses.push(field(
            py,
            "controller",
            if controller.eq("you")? { "eq" } else { "ne" },
            "$source.controller",
        )?);
    }
    if spec.getattr("source_exclusion")?.is_truthy()? {
        clauses.push(field(py, "card", "ne", "$source.ref")?);
    }
    let state = spec.getattr("state_predicate")?;
    if !state.is_none() {
        let counter = state.getattr("counter_name")?;
        if !counter.is_none() {
            clauses.push(field(
                py,
                "counter_names",
                "contains_any",
                PyList::new(py, [counter])?,
            )?);
        }
        let facts = state_facts(&state)?;
        if !facts.is_empty() {
            let prefix: String = host.get("PERMANENT_EVENT_STATE_PREFIX")?.extract()?;
            clauses.push(field(py, &format!("{prefix}version"), "eq", 1)?);
            for (name, value) in facts {
                clauses.push(field(py, &format!("{prefix}{name}"), "eq", value)?);
            }
        }
    }
    for (name, op) in [
        ("mana_value_min", "gte"),
        ("mana_value_max", "lte"),
        ("mana_value_equal", "eq"),
    ] {
        let value = spec.getattr(name)?;
        if !value.is_none() {
            clauses.push(field(py, "mana_value", op, value)?);
        }
    }
    let numeric = spec.getattr("numeric_characteristic")?;
    if !numeric.is_none() {
        let kind: String = numeric
            .getattr("characteristic")?
            .getattr("value")?
            .extract()?;
        let op = if numeric
            .getattr("comparison")?
            .getattr("value")?
            .eq("at_least")?
        {
            "gte"
        } else {
            "lte"
        };
        let value = numeric.getattr("value")?;
        if kind == "power_or_toughness" {
            clauses.push(junction(
                py,
                "any",
                vec![
                    field(py, "power", op, &value)?,
                    field(py, "toughness", op, &value)?,
                ],
            )?);
        } else {
            clauses.push(field(py, &kind, op, value)?);
        }
    }
    all(py, clauses)
}

fn permitted_subject(spec: &Object<'_>, state: &Object<'_>) -> PyResult<bool> {
    if !state.is_none()
        && ((!state.getattr("counter_name")?.is_none()
            && !state.getattr("minimum_counter_count")?.eq(1)?)
            || state.getattr("entered_this_turn")?.is_truthy()?)
    {
        return Ok(false);
    }
    for field in [
        "commander",
        "combat_state",
        "damage_history",
        "color_count_min",
        "color_count_equal",
    ] {
        if spec.getattr(field)?.is_truthy()? {
            return Ok(false);
        }
    }
    let numeric = spec.getattr("numeric_characteristic")?;
    Ok(!numeric.is_truthy()?
        || !numeric
            .getattr("characteristic")?
            .getattr("value")?
            .eq("total_power_and_toughness")?)
}

fn other_source_matches<'py>(
    host: &Host<'_, 'py>,
    candidate: &Object<'py>,
    card_name: &Object<'py>,
) -> PyResult<bool> {
    if host.fullmatch(PUBLIC_SELF, candidate)?.is_some() {
        return Ok(true);
    }
    Ok(card_name.is_truthy()?
        && host
            .get("SourceReferenceSpec")?
            .call1((card_name,))?
            .call_method1("matches", (candidate,))?
            .is_truthy()?)
}

fn general_binding<'py>(
    host: &Host<'_, 'py>,
    text: &Object<'py>,
    card_name: &Object<'py>,
) -> PyResult<Option<Object<'py>>> {
    let Some(matched) = host.fullmatch(ZONE_EVENT, text)? else {
        return Ok(None);
    };
    let mut subject = matched.get_item("subject")?;
    let mut source_union = false;
    if let Some(union) = host.fullmatch(SOURCE_UNION, &subject)? {
        if !other_source_matches(host, &union.get_item("self")?, card_name)? {
            return Ok(None);
        }
        subject = PyString::new(
            host.py(),
            &format!("another {}", group_text(&union, "other")?),
        )
        .into_any();
        source_union = true;
    }
    let Some(article) = host.fullmatch(SUBJECT_ARTICLE, subject)? else {
        return Ok(None);
    };
    let head = if lowercase(&article.get_item("article")?)? == "another" {
        "another target"
    } else {
        "target"
    };
    let query = article.get_item("query")?;
    let target = if let Some(opponents) = host.fullmatch(OPPONENTS_CONTROL, &query)? {
        format!(
            "{head} {} an opponent controls",
            group_text(&opponents, "query")?
        )
    } else {
        format!("{head} {}", query.extract::<String>()?)
    };
    let target = PyString::new(host.py(), &target).into_any();
    let Some((spec, token)) = subject_query(host, &target, true)? else {
        return Ok(None);
    };
    let state = spec.getattr("state_predicate")?;
    if !permitted_subject(&spec, &state)? {
        return Ok(None);
    }
    let py = host.py();
    let mut condition = subject_condition(host, &spec)?;
    let mut has_counter = false;
    if !state.is_none() {
        let minimum_total = state.getattr("minimum_total_counter_count")?;
        if !minimum_total.is_none() {
            // The sealed fact contains distinct positive counter kinds. It can
            // establish presence but cannot distinguish higher counter totals.
            if !minimum_total.eq(1)? {
                return Ok(None);
            }
            let mut clauses: Vec<_> = condition.into_iter().collect();
            clauses.push(field(py, "counter_names", "count_gte", 1)?);
            condition = all(py, clauses)?;
            has_counter = true;
        }
    }
    if let Some(token) = token {
        let mut clauses: Vec<_> = condition.into_iter().collect();
        clauses.push(field(py, "token", "eq", token)?);
        condition = all(py, clauses)?;
    }
    if source_union {
        let arms = PyList::empty(py);
        arms.append(field(py, "card", "eq", "$source.ref")?)?;
        arms.append(condition)?;
        condition = Some(keyed(py, "any", arms)?);
    }
    let verb = lowercase(&matched.get_item("verb")?)?;
    if verb.contains("your graveyard") {
        let mut clauses: Vec<_> = condition.into_iter().collect();
        clauses.push(field(py, "owner", "eq", "$source.controller")?);
        condition = all(py, clauses)?;
    }
    if verb == "enters from your graveyard" {
        let mut clauses: Vec<_> = condition.into_iter().collect();
        clauses.push(field(py, "from", "eq", "graveyard")?);
        condition = all(py, clauses)?;
    }
    let types_all = spec.getattr("types_all")?;
    let types_any = spec.getattr("types_any")?;
    let creature_only = types_all.contains("creature")?
        || types_any.eq(PyTuple::new(py, ["creature"])?)?
        || (spec.getattr("subtypes_any")?.is_truthy()?
            && !types_any.is_truthy()?
            && !types_all.is_truthy()?);
    let event = if verb.starts_with("enters") {
        "permanent.enter"
    } else if verb == "leaves the battlefield" {
        "permanent.leave"
    } else if verb == "dies" && creature_only {
        "creature.dies"
    } else {
        "permanent.graveyard"
    };
    let mut capabilities = vec![QUALIFIED];
    if !state.is_none() {
        if has_counter || !state.getattr("counter_name")?.is_none() {
            capabilities.push(COUNTER_QUALIFIED);
        }
        if !state_facts(&state)?.is_empty() {
            capabilities.push("trigger.event.state_qualified_zone_change");
        }
    }
    Ok(Some(host.binding(
        event,
        QUALIFIED_VARIANT,
        matched.get_item("body")?,
        ZONE_TEMPLATE,
        condition,
        &capabilities,
    )?))
}

fn historic_binding<'py>(
    host: &Host<'_, 'py>,
    text: &Object<'py>,
    card_name: &Object<'py>,
) -> PyResult<Option<Object<'py>>> {
    let Some(matched) = host.fullmatch(HISTORIC_ENTRY, text)? else {
        return Ok(None);
    };
    let py = host.py();
    let args = PyDict::new(py);
    args.set_item("card_name", card_name)?;
    if !host
        .get("public_event_source_subject")?
        .call((matched.get_item("source")?,), Some(&args))?
        .is_truthy()?
    {
        return Ok(None);
    }
    let historic = junction(
        py,
        "any",
        vec![
            field(py, "types", "contains_any", PyList::new(py, ["artifact"])?)?,
            field(
                py,
                "supertypes",
                "contains_any",
                PyList::new(py, ["legendary"])?,
            )?,
            field(py, "subtypes", "contains_any", PyList::new(py, ["saga"])?)?,
        ],
    )?;
    let other = junction(
        py,
        "all",
        vec![
            field(py, "card", "ne", "$source.ref")?,
            field(py, "controller", "eq", "$source.controller")?,
            field(py, "token", "eq", false)?,
            historic,
        ],
    )?;
    let condition = junction(
        py,
        "any",
        vec![field(py, "card", "eq", "$source.ref")?, other],
    )?;
    Ok(Some(host.binding(
        "permanent.enter",
        "source_or_controlled_nontoken_historic_entry",
        matched.get_item("body")?,
        "fixed-counter-permanent-entry-trigger-v1",
        Some(condition),
        &[],
    )?))
}

#[pyfunction]
fn noncreature_hand_return_condition(py: Python<'_>) -> PyResult<Clause<'_>> {
    let creature = field(py, "types", "contains_any", PyList::new(py, ["creature"])?)?;
    junction(
        py,
        "all",
        vec![field(py, "to", "eq", "hand")?, keyed(py, "not", creature)?],
    )
}

#[pyfunction]
fn qualified_zone_subject_query<'py>(
    target: &Object<'py>,
    allow_event_state: bool,
    namespace: &Bound<'py, PyDict>,
) -> PyResult<Option<Query<'py>>> {
    subject_query(&Host(namespace), target, allow_event_state)
}

#[pyfunction]
fn qualified_zone_subject_condition<'py>(
    spec: &Object<'py>,
    namespace: &Bound<'py, PyDict>,
) -> PyResult<Option<Clause<'py>>> {
    subject_condition(&Host(namespace), spec)
}

#[pyfunction]
fn qualified_zone_attached_player_entry<'py>(
    text: &Object<'py>,
    namespace: &Bound<'py, PyDict>,
) -> PyResult<Option<Object<'py>>> {
    let host = Host(namespace);
    let (matched, event, variant) = if let Some(creature) = host.fullmatch(ATTACHED_PLAYER_ENTRY, text)? {
        (creature, "creature.enter", ATTACHED_PLAYER_VARIANT)
    } else if let Some(land) = host.fullmatch(
        r"Whenever a land enchanted player controls enters, (?P<body>you create a 2/2 black Zombie creature token with decayed\.)",
        text,
    )? {
        (land, "land.enter", "attached_player_controls_entering_land")
    } else {
        return Ok(None);
    };
    let condition = field(
        host.py(),
        "source_attached_player",
        "eq",
        "$context.controller",
    )?;
    Ok(Some(host.binding(
        event,
        variant,
        matched.get_item("body")?,
        ZONE_TEMPLATE,
        Some(condition),
        &["attachment.reference.current_or_lki"],
    )?))
}

#[pyfunction]
fn qualified_zone_event_binding<'py>(
    text: &Object<'py>,
    card_name: &Object<'py>,
    namespace: &Bound<'py, PyDict>,
) -> PyResult<Option<Object<'py>>> {
    let host = Host(namespace);
    let py = host.py();
    if let Some(matched) = host.fullmatch(ALL_GRAVEYARD_PERMANENT_ENTRY, text)? {
        return Ok(Some(host.binding(
            "permanent.enter",
            QUALIFIED_VARIANT,
            matched.get_item("body")?,
            ZONE_TEMPLATE,
            Some(field(py, "from", "eq", "graveyard")?),
            &[QUALIFIED],
        )?));
    }
    if let Some(matched) = host.fullmatch(NONCREATURE_RETURN, text)? {
        return Ok(Some(host.binding(
            "permanent.leave",
            QUALIFIED_VARIANT,
            matched.get_item("body")?,
            ZONE_TEMPLATE,
            Some(noncreature_hand_return_condition(py)?),
            &[QUALIFIED],
        )?));
    }
    let exile = host
        .get("_BATTLEFIELD_CREATURE_EXILE")?
        .call_method1("fullmatch", (text,))?;
    if !exile.is_none() {
        let condition = junction(
            py,
            "all",
            vec![
                field(py, "types", "contains_any", PyList::new(py, ["creature"])?)?,
                field(py, "to", "eq", "exile")?,
            ],
        )?;
        return Ok(Some(host.binding(
            "permanent.leave",
            QUALIFIED_VARIANT,
            exile.get_item("body")?,
            ZONE_TEMPLATE,
            Some(condition),
            &[QUALIFIED],
        )?));
    }
    if let Some(historic) = historic_binding(&host, text, card_name)? {
        return Ok(Some(historic));
    }
    general_binding(&host, text, card_name)
}

#[pyfunction]
fn native_source_or_zombie_entry_shrink_body(text: &str) -> Option<&'static str> {
    let material = text.split_whitespace().collect::<Vec<_>>().join(" ");
    material
        .eq_ignore_ascii_case(concat!(
            "Whenever this creature or another Zombie enters, ",
            "all non-Zombie creatures get -1/-1 until end of turn."
        ))
        .then_some("all non-Zombie creatures get -1/-1 until end of turn.")
}

#[pyfunction]
fn public_zone_binding_from_spec<'py>(
    spec: &Object<'py>,
    binding_type: &Object<'py>,
    event_type: &Object<'py>,
) -> PyResult<Option<Object<'py>>> {
    if spec.is_none() {
        return Ok(None);
    }
    let args = PyDict::new(spec.py());
    args.set_item("event", event_type.call1((spec.getattr("event")?,))?)?;
    for (key, name) in [
        ("variant", "variant"),
        ("body", "body"),
        ("public_condition", "condition"),
        ("public_active_zone", "active_zone"),
        ("public_mechanic", "mechanic"),
        ("public_template_id", "template_id"),
        ("public_capabilities", "capabilities"),
    ] {
        args.set_item(key, spec.getattr(name)?)?;
    }
    Ok(Some(binding_type.call((), Some(&args))?))
}

#[pyfunction]
fn native_second_landfall_counter_replacement_text(text: &str) -> bool {
    text.eq_ignore_ascii_case(concat!(
        "Put a +1/+1 counter on target creature you control. ",
        "If this is the second time this ability has resolved this turn, ",
        "double the number of +1/+1 counters on that creature instead."
    ))
}

#[pyfunction]
fn native_tapped_land_entry_modal_text(header: &str, untap: &str, tap: &str) -> bool {
    header.eq_ignore_ascii_case("Whenever a land you control enters tapped, choose one —")
        && untap.eq_ignore_ascii_case("• Untap that land.")
        && tap.eq_ignore_ascii_case("• Tap target nonland permanent an opponent controls.")
}

#[pyfunction]
fn native_entry_aura_reattachment_body(text: &str) -> Option<&str> {
    const ENTRY_PREFIX: &str = "Whenever a creature enters, ";
    const BODY: &str = "you may attach this Aura to that creature.";
    let prefix = text.get(..ENTRY_PREFIX.len())?;
    let body = text.get(ENTRY_PREFIX.len()..)?;
    (prefix.eq_ignore_ascii_case(ENTRY_PREFIX) && body.eq_ignore_ascii_case(BODY)).then_some(body)
}

#[pyfunction]
fn native_attack_or_opponent_spell_target_modal_text(
    header: &str,
    damage: &str,
    exile: &str,
) -> bool {
    header.eq_ignore_ascii_case(concat!(
        "Whenever this creature attacks or becomes the target of a spell an opponent controls, ",
        "choose one —"
    )) && damage.eq_ignore_ascii_case("• This creature deals 3 damage to each opponent.")
        && exile.eq_ignore_ascii_case(concat!(
            "• Exile the top two cards of your library. Choose one of them. ",
            "Until the end of your next turn, you may play that card."
        ))
}

#[pyfunction]
fn native_source_death_power_rad_text(text: &str) -> bool {
    text.eq_ignore_ascii_case(concat!(
        "When this creature dies, each opponent gets a number of rad counters ",
        "equal to its power."
    ))
}

#[pyfunction]
fn native_source_death_power_basic_land_search_text(text: &str) -> bool {
    text.eq_ignore_ascii_case(concat!(
        "When this creature dies, search your library for up to X basic land cards, ",
        "where X is this creature's power, put them onto the battlefield, then shuffle."
    ))
}

#[pyfunction]
fn native_discard_subtype_treasure(text: &str) -> Option<Vec<&'static str>> {
    text.trim()
        .eq_ignore_ascii_case(concat!(
            "Whenever you discard an Island, Pirate, or Vehicle card, ",
            "create a tapped Treasure token."
        ))
        .then_some(vec!["island", "pirate", "vehicle"])
}

#[pyfunction]
fn native_graveyard_land_life_loss(text: &str) -> bool {
    text.trim()
        .eq_ignore_ascii_case("When this land enters from a graveyard, you lose 2 life.")
}

#[pyfunction]
fn native_death_blocking_draw(text: &str) -> Option<bool> {
    match text
        .trim()
        .replace('\u{2019}', "'")
        .to_ascii_lowercase()
        .as_str()
    {
        "when this creature dies, if it wasn't blocking, draw a card." => Some(false),
        "when this creature dies, if it was blocking, draw a card." => Some(true),
        _ => None,
    }
}

#[pyfunction]
fn native_grouped_arrival_subtypes(
    subject: &str,
    canonical: &Bound<'_, PyAny>,
) -> PyResult<Option<String>> {
    let lower = subject.to_ascii_lowercase();
    let Some(list) = lower
        .strip_prefix("other ")
        .and_then(|s| s.strip_suffix(" you control"))
    else {
        return Ok(None);
    };
    let Some((first, last)) = list.split_once(", and/or ") else {
        return Ok(None);
    };
    let mut types = Vec::new();
    for surface in first.split(", ").chain(std::iter::once(last)) {
        let Some(subtype) = canonical.call1((surface,))?.extract::<Option<String>>()? else {
            return Ok(None);
        };
        if subtype == surface || types.contains(&subtype) {
            return Ok(None);
        }
        types.push(subtype);
    }
    if !(3..=4).contains(&types.len()) {
        return Ok(None);
    }
    let last = types.pop().unwrap();
    Ok(Some(format!(
        "another {}, or {last} you control",
        types.join(", ")
    )))
}

pub(crate) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(native_graveyard_land_life_loss, module)?)?;
    module.add_function(wrap_pyfunction!(native_discard_subtype_treasure, module)?)?;
    module.add_function(wrap_pyfunction!(native_death_blocking_draw, module)?)?;
    module.add_function(wrap_pyfunction!(native_grouped_arrival_subtypes, module)?)?;
    module.add_function(wrap_pyfunction!(
        native_source_death_power_basic_land_search_text,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        native_source_death_power_rad_text,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        native_attack_or_opponent_spell_target_modal_text,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        native_entry_aura_reattachment_body,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        native_tapped_land_entry_modal_text,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        native_second_landfall_counter_replacement_text,
        module
    )?)?;
    module.add("QUALIFIED_ZONE_CAPABILITY", QUALIFIED)?;
    module.add("COUNTER_QUALIFIED_ZONE_CAPABILITY", COUNTER_QUALIFIED)?;
    module.add("QUALIFIED_ZONE_VARIANT", QUALIFIED_VARIANT)?;
    module.add(
        "ATTACHED_PLAYER_CREATURE_ENTRY_VARIANT",
        ATTACHED_PLAYER_VARIANT,
    )?;
    module.add(
        "QUALIFIED_ZONE_BATTLEFIELD_EXILE_PATTERN",
        BATTLEFIELD_EXILE,
    )?;
    module.add_function(wrap_pyfunction!(noncreature_hand_return_condition, module)?)?;
    module.add_function(wrap_pyfunction!(qualified_zone_subject_query, module)?)?;
    module.add_function(wrap_pyfunction!(qualified_zone_subject_condition, module)?)?;
    module.add_function(wrap_pyfunction!(
        qualified_zone_attached_player_entry,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(qualified_zone_event_binding, module)?)?;
    module.add_function(wrap_pyfunction!(public_zone_binding_from_spec, module)?)?;
    module.add_function(wrap_pyfunction!(
        native_source_or_zombie_entry_shrink_body,
        module
    )?)?;
    Ok(())
}
