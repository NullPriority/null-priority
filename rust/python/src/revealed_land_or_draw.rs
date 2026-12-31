//! Typed public reveal result shapes and their closed compiler procedures.

use pyo3::exceptions::{PyKeyError, PyNameError, PyTypeError, PyValueError};
use pyo3::prelude::*;
use pyo3::types::{PyBool, PyDict, PyInt, PyList, PySet, PyString, PyTuple};

const REVEAL_ONE: &str = "reveal_controller_library_top_for_placement";
const PLACE_ONE: &str = "place_revealed_controller_library_top";
const ENTER_ONE: &str = "put_revealed_library_top_onto_battlefield";
const REVEAL_ALL: &str = "reveal_each_library_top";
const REVEAL_ALL_MECHANIC: &str = "public-library-top-result";
const REVEAL_ALL_CAP: &str = "library.top.reveal_each_player_result";
const LAND_OR_HAND: &str = "library.top.revealed_land_or_hand";
const SCRY_LAND_OR_DRAW: &str = "library.top.scry_revealed_land_or_draw";
const BASE: [&str; 3] = [
    "library.select.fixed_controller",
    "library.select.battlefield_controller",
    "effect.choice.optional_fixed",
];
const SHAPE: [&str; 6] = [
    "op",
    "schema_version",
    "player",
    "required_type",
    "entry_optional",
    "fallback",
];
const PUMP: &str = "modify_all_matching_permanents_until_end_of_turn";
const HEADER: &str = concat!(
    r"Each player reveals the top card of (?:their|his or her) library\. ",
    r"For each (?P<kind>land|nonland) card revealed this way, (?P<body>.+)\. Then each player draws a card\."
);
const LAND_NONLAND: &str = concat!(
    r"(?P<token>.+)\. Then (?P<pump>creatures you control get \+1/\+1 until end of turn) ",
    r"for each nonland card revealed this way"
);
const MANA_AND_LIFE: &str = r"(?P<mana>add \{[WUBRGC]\}) and you gain 1 life";
const PLACEMENT: &str = concat!(
    r"Reveal the top card of your library\. ",
    r"If it['’]s a (?P<kind>creature|permanent|land) card, (?P<optional>you may )?put it onto the battlefield\. ",
    r"Otherwise, (?P<fallback>you may put (?:it|that card) on the bottom of your library|",
    r"put it into your graveyard|put (?:it|that card) into your hand)\."
);
const SCRY_CREATURE: &str = concat!(
    r"(?P<scry>Scry [^,.]+), then reveal the top card of your library\. ",
    r"If it['’]s a creature card, you draw cards equal to its power and you gain life equal to its toughness\."
);
const SCRY_LAND: &str = concat!(
    r"(?P<scry>Scry [^,.]+), then reveal the top card of your library\. ",
    r"If it['’]s a land card, put it onto the battlefield tapped\. Otherwise, draw a card\."
);

type Object<'py> = Bound<'py, PyAny>;
type Namespace<'py> = Bound<'py, PyDict>;
struct Host<'a, 'py>(&'a Namespace<'py>);
impl<'py> Host<'_, 'py> {
    fn py(&self) -> Python<'py> {
        self.0.py()
    }
    fn get(&self, name: &str) -> PyResult<Object<'py>> {
        self.0
            .get_item(name)?
            .ok_or_else(|| PyNameError::new_err(format!("name '{name}' is not defined")))
    }
    fn call(&self, name: &str, arg: &Object<'py>) -> PyResult<Object<'py>> {
        self.get(name)?.call1((arg,))
    }
    fn regex(&self, pattern: &str, text: &Object<'py>) -> PyResult<Option<Object<'py>>> {
        let value = self.get("_regex_fullmatch")?.call1((pattern, text, 2))?;
        Ok((!value.is_none()).then_some(value))
    }
}
macro_rules! wire {
    ($py:expr,$($key:literal=>$value:expr),* $(,)?)=>{{let out=PyDict::new($py);$(out.set_item($key,$value)?;)*out}};
}
fn invalid(detail: &str) -> PyErr {
    PyValueError::new_err(detail.to_owned())
}
fn optional<'py>(value: &Object<'py>, key: &str) -> PyResult<Object<'py>> {
    value.call_method1("get", (key,))
}
fn seq(value: &Object<'_>) -> bool {
    value.is_instance_of::<PyTuple>() || value.is_instance_of::<PyList>()
}
fn mapping(value: &Object<'_>) -> PyResult<bool> {
    value.is_instance(&value.py().import("collections.abc")?.getattr("Mapping")?)
}
fn fields(value: &Object<'_>, names: &[&str]) -> PyResult<bool> {
    if !mapping(value)? {
        return Ok(false);
    }
    let keys = value.py().get_type::<PySet>().call1((value,))?;
    if keys.len()? != names.len() {
        return Ok(false);
    }
    for name in names {
        if !keys.contains(name)? {
            return Ok(false);
        }
    }
    Ok(true)
}
fn values<'py>(object: &Object<'py>) -> PyResult<Vec<Object<'py>>> {
    object.try_iter()?.collect()
}
fn folded(value: &Object<'_>) -> PyResult<String> {
    value.call_method0("casefold")?.extract()
}
fn normalize<'py>(value: &Object<'py>) -> PyResult<Object<'py>> {
    PyString::new(value.py(), " ").call_method1(
        "join",
        (value.call_method0("strip")?.call_method0("split")?,),
    )
}
fn narrow_failure(error: &PyErr, py: Python<'_>) -> bool {
    error.is_instance_of::<PyValueError>(py)
        || error.is_instance_of::<PyTypeError>(py)
        || error.is_instance_of::<PyKeyError>(py)
}

fn version(kind: &str, optional: bool, fallback: &str) -> Option<u8> {
    match (kind, optional, fallback) {
        ("creature", false, "optional_bottom" | "graveyard")
        | ("permanent", true, "optional_bottom") => Some(1),
        ("land", false, "hand") => Some(2),
        ("land", false, "draw") => Some(3),
        _ => None,
    }
}
fn typed_version(kind: &Object<'_>, optional: &Object<'_>, fallback: &Object<'_>) -> PyResult<u8> {
    if kind.is_exact_instance_of::<PyString>()
        && optional.is_exact_instance_of::<PyBool>()
        && fallback.is_exact_instance_of::<PyString>()
        && let Some(value) = version(
            kind.cast::<PyString>()?.to_str()?,
            optional.is_truthy()?,
            fallback.cast::<PyString>()?.to_str()?,
        )
    {
        return Ok(value);
    }
    Err(invalid(
        "A revealed top-card result needs its exact type test and destinations",
    ))
}
fn caps(py: Python<'_>, version: u8) -> PyResult<Bound<'_, PyTuple>> {
    let mut inputs = BASE.to_vec();
    if version == 2 {
        inputs.push(LAND_OR_HAND);
    }
    if version == 3 {
        inputs.extend([SCRY_LAND_OR_DRAW, "zone.draw.library_to_hand"]);
    }
    PyTuple::new(py, inputs)
}

#[pyfunction]
fn revealed_one_version<'py>(
    kind: &Object<'py>,
    optional: &Object<'py>,
    fallback: &Object<'py>,
) -> PyResult<u8> {
    typed_version(kind, optional, fallback)
}
#[pyfunction]
fn revealed_one_caps<'py>(
    kind: &Object<'py>,
    optional: &Object<'py>,
    fallback: &Object<'py>,
) -> PyResult<Bound<'py, PyTuple>> {
    caps(kind.py(), typed_version(kind, optional, fallback)?)
}
#[pyfunction]
fn revealed_one_effect<'py>(
    kind: &Object<'py>,
    optional: &Object<'py>,
    fallback: &Object<'py>,
) -> PyResult<Namespace<'py>> {
    Ok(
        wire!(kind.py(),"op"=>REVEAL_ONE,"schema_version"=>typed_version(kind,optional,fallback)?,"player"=>"$controller",
             "required_type"=>kind,"entry_optional"=>optional,"fallback"=>fallback),
    )
}
#[pyfunction]
fn revealed_one_from_effect<'py>(
    cls: &Object<'py>,
    effect: &Object<'py>,
    player: &Object<'py>,
) -> PyResult<Object<'py>> {
    let bad = || invalid("The revealed top-card result has a closed descriptor");
    if !fields(effect, &SHAPE)?
        || !effect.get_item("op")?.eq(REVEAL_ONE)?
        || !effect.get_item("player")?.eq(player)?
    {
        return Err(bad());
    }
    let declared = effect.get_item("schema_version")?;
    if !declared.is_exact_instance_of::<PyInt>() {
        return Err(bad());
    }
    let kind = effect.get_item("required_type")?;
    let optional = effect.get_item("entry_optional")?;
    let fallback = effect.get_item("fallback")?;
    if !declared.eq(typed_version(&kind, &optional, &fallback)?)? {
        return Err(invalid(
            "The revealed top-card result changed its descriptor version",
        ));
    }
    cls.call1((kind, optional, fallback))
}
#[pyfunction]
fn revealed_one_matches<'py>(kind: &Object<'py>, types: &Object<'py>) -> PyResult<bool> {
    if !kind.eq("permanent")? {
        return types.contains(kind);
    }
    let possible = PySet::new(
        kind.py(),
        [
            "artifact",
            "battle",
            "creature",
            "enchantment",
            "land",
            "planeswalker",
        ],
    )?;
    Ok(possible
        .call_method1("intersection", (types,))?
        .is_truthy()?)
}
#[pyfunction]
fn is_scry_land_choice(effect: &Object<'_>) -> PyResult<bool> {
    let version = optional(effect, "schema_version")?;
    Ok(optional(effect, "op")?.eq(REVEAL_ONE)?
        && version.is_exact_instance_of::<PyInt>()
        && version.eq(3)?)
}
#[pyfunction]
fn native_scry_reveal_land_capabilities<'py>(
    effects: &Object<'py>,
    target: &Object<'py>,
    mechanics: &Object<'py>,
    namespace: &Namespace<'py>,
) -> PyResult<Bound<'py, PyTuple>> {
    let host = Host(namespace);
    let py = host.py();
    if !target.is_none() || effects.len()? != 2 || !is_scry_land_choice(&effects.get_item(1)?)? {
        return Ok(PyTuple::empty(py));
    }
    let args = wire!(py,"effects"=>PyTuple::new(py,[effects.get_item(0)?])?,"target_schema"=>py.None(),"mechanic_ids"=>mechanics);
    let scry = host
        .get("_fixed_scry_node_capabilities")?
        .call((), Some(&args))?;
    if !scry.is_truthy()? {
        return Ok(PyTuple::empty(py));
    }
    let input = effects.get_item(1)?;
    let spec = match host
        .get("OneRevealedCardPlacement")?
        .call_method1("from_effect", (input,))
    {
        Ok(value) => value,
        Err(error) if narrow_failure(&error, py) => return Ok(PyTuple::empty(py)),
        Err(error) => return Err(error),
    };
    let mut required = values(&scry)?;
    required.extend(values(&spec.getattr("capabilities")?)?);
    PyTuple::new(py, required)
}

fn same_activation_catalog<'py>(host: &Host<'_, 'py>, program: &Object<'py>) -> PyResult<bool> {
    let handlers = program.getattr("handlers")?;
    let cost = program.getattr("cost_schema")?;
    let event = program.getattr("event")?;
    let zone = program.getattr("active_zone")?;
    if !event.eq("activate")?
        || !zone.eq("battlefield")?
        || !program.getattr("event_condition")?.is_none()
        || !program.getattr("trigger_limit")?.is_none()
        || handlers.len()? != 1
        || !mapping(&cost)?
    {
        return Ok(false);
    }
    let descriptor = handlers.get_item(0)?;
    if !mapping(&descriptor)?
        || !optional(&descriptor, "schema_version")?.is_exact_instance_of::<PyInt>()
    {
        return Ok(false);
    }
    let ability = match host.call("_validate_activation_catalog", &descriptor) {
        Ok(ability) => ability,
        Err(error) if narrow_failure(&error, host.py()) => return Ok(false),
        Err(error) => return Err(error),
    };
    if !ability
        .getattr("builtin_semantic_key")?
        .eq(program.getattr("key")?)?
        || !ability
            .getattr("zones")?
            .eq(PyTuple::new(host.py(), [zone])?)?
        || ability.getattr("mana_ability")?.is_truthy()?
        || ability.getattr("sorcery_speed")?.is_truthy()?
        || ability.getattr("activation_conditions")?.is_truthy()?
        || !ability.getattr("activation_limit")?.is_none()
        || !ability.getattr("target_schema")?.is_none()
    {
        return Ok(false);
    }
    let stable = host.get("stable_json")?;
    stable
        .call1((host.call("_activated_ability_cost", &ability)?,))?
        .eq(stable.call1((host.call("thaw_value", &cost)?,))?)
}

#[pyfunction]
fn native_scry_reveal_land_runtime<'py>(
    program: &Object<'py>,
    namespace: &Namespace<'py>,
) -> PyResult<Bound<'py, PyTuple>> {
    let host = Host(namespace);
    let py = host.py();
    let effects = program.getattr("effects")?;
    let mut handled = program
        .getattr("capability_dependencies")?
        .contains(SCRY_LAND_OR_DRAW)?;
    if !handled {
        for effect in effects.try_iter()? {
            if is_scry_land_choice(&effect?)? {
                handled = true;
                break;
            }
        }
    }
    if !handled {
        return Ok(PyTuple::empty(py));
    }
    let required = native_scry_reveal_land_capabilities(
        &effects,
        &program.getattr("target_schema")?,
        &program.getattr("coverage")?,
        namespace,
    )?;
    if required.is_empty() || !same_activation_catalog(&host, program)? {
        return Err(invalid(
            "Revealed land or draw requires the original ordered scry and top-card result",
        ));
    }
    Ok(required)
}

fn compiled<'py>(
    py: Python<'py>,
    id: &str,
    effects: Vec<Object<'py>>,
    mechanics: Vec<Object<'py>>,
) -> PyResult<Object<'py>> {
    Ok(PyTuple::new(
        py,
        [
            PyString::new(py, id).into_any(),
            PyTuple::new(py, effects)?.into_any(),
            py.None().into_bound(py),
            PyTuple::new(py, mechanics)?.into_any(),
        ],
    )?
    .into_any())
}
fn keyword<'py>(py: Python<'py>, id: &str) -> Object<'py> {
    PyString::new(py, id).into_any()
}

fn placement<'py>(host: &Host<'_, 'py>, text: &Object<'py>) -> PyResult<Option<Object<'py>>> {
    let Some(matched) = host.regex(PLACEMENT, &normalize(text)?)? else {
        return Ok(None);
    };
    let tail = folded(&matched.get_item("fallback")?)?;
    let fallback = if tail.ends_with("your hand") {
        "hand"
    } else if tail.starts_with("you may") {
        "optional_bottom"
    } else {
        "graveyard"
    };
    let result = host.get("OneRevealedCardPlacement")?.call1((
        folded(&matched.get_item("kind")?)?,
        matched.get_item("optional")?.is_truthy()?,
        fallback,
    ));
    let spec = match result {
        Ok(value) => value,
        Err(error) if error.is_instance_of::<PyValueError>(host.py()) => return Ok(None),
        Err(error) => return Err(error),
    };
    Ok(Some(compiled(
        host.py(),
        "one-revealed-card-placement-v1",
        vec![spec.call_method0("effect")?],
        vec![keyword(host.py(), "fixed-library-selection")],
    )?))
}

fn scry_reveal<'py>(
    host: &Host<'_, 'py>,
    text: &Object<'py>,
    land: bool,
) -> PyResult<Option<Object<'py>>> {
    let material = normalize(text)?;
    let material = if land {
        material
    } else {
        host.call("without_ability_word_label", &material)?
    };
    if material.is_none() {
        return Ok(None);
    }
    let Some(matched) = host.regex(if land { SCRY_LAND } else { SCRY_CREATURE }, &material)? else {
        return Ok(None);
    };
    let scry = host.call("fixed_scry_effect_template", &matched.get_item("scry")?)?;
    if scry.is_none() {
        return Ok(None);
    }
    let scry = scry.call_method0("compiled")?;
    let mut effects = values(&scry.get_item(1)?)?;
    let mut mechanics = values(&scry.get_item(3)?)?;
    let template = if land {
        let placement = host
            .get("OneRevealedCardPlacement")?
            .call1(("land", false, "draw"))?;
        effects.push(placement.call_method0("effect")?);
        mechanics.push(keyword(host.py(), "fixed-library-selection"));
        "scry-public-revealed-land-or-draw-v1"
    } else {
        effects.push(host.get("revealed_creature_effect")?.call0()?);
        mechanics.push(host.get("REVEALED_CREATURE_MECHANIC")?);
        "scry-revealed-creature-results-v1"
    };
    Ok(Some(compiled(host.py(), template, effects, mechanics)?))
}

fn public_reveal<'py>(
    host: &Host<'_, 'py>,
    text: &Object<'py>,
    compile_literal: &Object<'py>,
) -> PyResult<Option<Object<'py>>> {
    let py = host.py();
    let material = host.call("without_ability_word_label", &normalize(text)?)?;
    if material.is_none() {
        return Ok(None);
    }
    let Some(matched) = host.regex(HEADER, &material)? else {
        return Ok(None);
    };
    let kind = folded(&matched.get_item("kind")?)?;
    let body = matched.get_item("body")?;
    let mut clauses = Vec::new();
    if kind == "land"
        && let Some(pair) = host.regex(LAND_NONLAND, &body)?
    {
        clauses.push(("land", pair.get_item("token")?));
        clauses.push(("nonland", pair.get_item("pump")?));
    } else if kind == "nonland"
        && let Some(pair) = host.regex(MANA_AND_LIFE, &body)?
    {
        clauses.push(("nonland", pair.get_item("mana")?));
        clauses.push(("nonland", keyword(py, "You gain 1 life")));
    } else {
        clauses.push((kind.as_str(), body));
    }
    let mut followups = Vec::new();
    for (scope, clause) in clauses {
        let args = wire!(py,"flags"=>2);
        let literal = host
            .get("_regex_sub")?
            .call((r"^you create ", "Create ", clause), Some(&args))?;
        let literal = literal.call_method1("__add__", (".",))?;
        let result = compile_literal.call1((literal,))?;
        let effects = result.get_item(1)?;
        if result.get_item(0)?.is_none() || effects.len()? != 1 || !result.get_item(2)?.is_none() {
            return Ok(None);
        }
        followups.push(PyTuple::new(
            py,
            [
                keyword(py, scope),
                host.call("FrozenMap", &effects.get_item(0)?)?,
            ],
        )?);
    }
    let spec = match host
        .get("RevealedLibraryTopSpec")?
        .call1((PyTuple::new(py, followups)?,))
    {
        Ok(value) => value,
        Err(error) if narrow_failure(&error, py) => return Ok(None),
        Err(error) => return Err(error),
    };
    Ok(Some(compiled(
        py,
        "public-library-top-result-v1",
        vec![spec.call_method0("effect")?],
        vec![keyword(py, REVEAL_ALL_MECHANIC)],
    )?))
}

#[pyfunction]
fn native_private_placement_template<'py>(
    text: &Object<'py>,
    namespace: &Namespace<'py>,
) -> PyResult<Option<Object<'py>>> {
    placement(&Host(namespace), text)
}
#[pyfunction]
fn native_scry_creature_template<'py>(
    text: &Object<'py>,
    namespace: &Namespace<'py>,
) -> PyResult<Option<Object<'py>>> {
    scry_reveal(&Host(namespace), text, false)
}
#[pyfunction]
fn native_scry_land_template<'py>(
    text: &Object<'py>,
    namespace: &Namespace<'py>,
) -> PyResult<Option<Object<'py>>> {
    scry_reveal(&Host(namespace), text, true)
}
#[pyfunction]
fn native_public_reveal_result_template<'py>(
    text: &Object<'py>,
    compiler: &Object<'py>,
    namespace: &Namespace<'py>,
) -> PyResult<Option<Object<'py>>> {
    public_reveal(&Host(namespace), text, compiler)
}
#[pyfunction]
fn native_public_reveal_template<'py>(
    text: &Object<'py>,
    folded: &str,
    compiler: &Object<'py>,
    namespace: &Namespace<'py>,
) -> PyResult<Option<Object<'py>>> {
    let host = Host(namespace);
    if folded.contains("you draw cards equal to its power") {
        return scry_reveal(&host, text, false);
    }
    if folded.starts_with("scry ") && folded.contains("otherwise, draw") {
        return scry_reveal(&host, text, true);
    }
    if folded.starts_with("reveal the top card of your library.") && folded.contains("otherwise,") {
        return placement(&host, text);
    }
    if folded.contains("card revealed this way") && folded.contains("each player reveals") {
        return public_reveal(&host, text, compiler);
    }
    Ok(None)
}

fn followup_capabilities<'py>(host: &Host<'_, 'py>, effect: &Object<'py>) -> PyResult<Object<'py>> {
    let py = host.py();
    let op = optional(effect, "op")?;
    if op.eq(PUMP)? {
        let literal = host.call("thaw_value", effect)?;
        if !fields(&literal, &["op", "predicate", "power", "toughness"])? {
            return Ok(PyTuple::empty(py).into_any());
        }
        let predicate = literal.get_item("predicate")?;
        let matching = predicate.eq(host.get("_CREATURES")?.call_method0("to_dict")?)?
            || predicate.eq(host.get("_ATTACKERS")?.call_method0("to_dict")?)?;
        if !matching
            || !literal.get_item("power")?.eq(1)?
            || !literal.get_item("toughness")?.eq(1)?
        {
            return Ok(PyTuple::empty(py).into_any());
        }
        let args = wire!(py,"effects"=>PyTuple::new(py,[literal])?,"target_schema"=>py.None(),"mechanic_ids"=>("cr-611-continuous-effects",));
        return host
            .get("fixed_resolution_characteristic_set_node_capabilities")?
            .call((), Some(&args));
    }
    if op.eq("mana")? {
        if !fields(effect, &["op", "player", "color", "amount", "source"])?
            || !effect.get_item("amount")?.eq(1)?
        {
            return Ok(PyTuple::empty(py).into_any());
        }
        let args = wire!(py,"effects"=>PyTuple::new(py,[effect])?,"target_schema"=>py.None(),"mechanic_ids"=>("fixed-resolution-mana",));
        return host
            .get("fixed_resolution_mana_capabilities")?
            .call((), Some(&args));
    }
    if op.eq("create_token")?
        || op.eq("place_counters")?
        || op.eq("life")? && optional(effect, "delta")?.eq(1)?
    {
        return host.call("fixed_followup_capabilities", effect);
    }
    Ok(PyTuple::empty(py).into_any())
}

#[pyfunction]
fn reveal_all_validate<'py>(followups: &Object<'py>, namespace: &Namespace<'py>) -> PyResult<()> {
    let host = Host(namespace);
    let rows = values(followups)?;
    let mut form = Vec::new();
    for row in &rows {
        if row.len()? != 2 {
            return Err(invalid(
                "Public library reveal needs a closed counted instruction sequence",
            ));
        }
        form.push((
            row.get_item(0)?.extract::<String>()?,
            optional(&row.get_item(1)?, "op")?.extract::<String>()?,
        ));
    }
    let form = form
        .iter()
        .map(|(kind, op)| (kind.as_str(), op.as_str()))
        .collect::<Vec<_>>();
    match form.as_slice() {
        [("nonland", "create_token" | "place_counters" | PUMP)]
        | [("land", "create_token"), ("nonland", PUMP)]
        | [("nonland", "mana"), ("nonland", "life")] => {}
        _ => {
            return Err(invalid(
                "Public library reveal needs a closed counted instruction sequence",
            ));
        }
    }
    for row in &rows {
        if !followup_capabilities(&host, &row.get_item(1)?)?.is_truthy()? {
            return Err(invalid(
                "Public library reveal needs a closed counted instruction sequence",
            ));
        }
    }
    if form.as_slice() == [("land", "create_token"), ("nonland", PUMP)] {
        let predicate = rows[1].get_item(1)?.get_item("predicate")?;
        let initial = host.call(
            "FrozenMap",
            &host.get("_CREATURES")?.call_method0("to_dict")?,
        )?;
        if !predicate.eq(initial)? {
            return Err(invalid(
                "The two-count reveal must modify the controller's creature set",
            ));
        }
    }
    Ok(())
}

#[pyfunction]
fn reveal_all_capabilities<'py>(
    followups: &Object<'py>,
    namespace: &Namespace<'py>,
) -> PyResult<Bound<'py, PyTuple>> {
    let host = Host(namespace);
    let py = host.py();
    let ids = PySet::new(py, [REVEAL_ALL_CAP, "zone.draw.library_to_hand"])?;
    for row in followups.try_iter()? {
        for cap in followup_capabilities(&host, &row?.get_item(1)?)?.try_iter()? {
            ids.add(cap?)?;
        }
    }
    let sorted = py.import("builtins")?.getattr("sorted")?.call1((ids,))?;
    PyTuple::new(py, values(&sorted)?)
}

#[pyfunction]
fn reveal_all_effect<'py>(
    followups: &Object<'py>,
    namespace: &Namespace<'py>,
) -> PyResult<Namespace<'py>> {
    let host = Host(namespace);
    let py = host.py();
    let instructions = PyList::empty(py);
    for row in followups.try_iter()? {
        let row = row?;
        instructions.append(
            wire!(py,"kind"=>row.get_item(0)?,"effect"=>host.call("thaw_value",&row.get_item(1)?)?),
        )?;
    }
    Ok(
        wire!(py,"op"=>REVEAL_ALL,"followup"=>wire!(py,"schema_version"=>1,"instructions"=>instructions)),
    )
}

#[pyfunction]
fn reveal_all_from_effect<'py>(
    cls: &Object<'py>,
    effect: &Object<'py>,
    namespace: &Namespace<'py>,
) -> PyResult<Object<'py>> {
    let host = Host(namespace);
    let py = host.py();
    let bad = || invalid("Public library reveal descriptor is malformed");
    if !fields(effect, &["op", "followup"])? || !effect.get_item("op")?.eq(REVEAL_ALL)? {
        return Err(bad());
    }
    let raw = effect.get_item("followup")?;
    if !fields(&raw, &["schema_version", "instructions"])? {
        return Err(bad());
    }
    let version = raw.get_item("schema_version")?;
    let rows = raw.get_item("instructions")?;
    if !version.is_exact_instance_of::<PyInt>()
        || !version.eq(1)?
        || !seq(&rows)
        || !(1..=2).contains(&rows.len()?)
    {
        return Err(bad());
    }
    let mut followups = Vec::new();
    for row in rows.try_iter()? {
        let row = row?;
        let bad = || invalid("Public library reveal instruction is malformed");
        if !fields(&row, &["kind", "effect"])? {
            return Err(bad());
        }
        let kind = row.get_item("kind")?;
        let effect = row.get_item("effect")?;
        if (!kind.eq("land")? && !kind.eq("nonland")?)
            || !mapping(&effect)?
            || !optional(&effect, "op")?.is_instance_of::<PyString>()
        {
            return Err(bad());
        }
        followups.push(PyTuple::new(py, [kind, host.call("FrozenMap", &effect)?])?);
    }
    cls.call1((PyTuple::new(py, followups)?,))
}

#[pyfunction]
fn reveal_all_count_results<'py>(
    followups: &Object<'py>,
    lands: &Object<'py>,
    nonlands: &Object<'py>,
    namespace: &Namespace<'py>,
) -> PyResult<Object<'py>> {
    let host = Host(namespace);
    let py = host.py();
    if !lands.is_exact_instance_of::<PyInt>()
        || !nonlands.is_exact_instance_of::<PyInt>()
        || lands.lt(0)?
        || nonlands.lt(0)?
    {
        return Err(invalid("Public library reveal counts are malformed"));
    }
    let mut effects = Vec::new();
    for row in followups.try_iter()? {
        let row = row?;
        let kind = row.get_item(0)?;
        let effect = row.get_item(1)?;
        let value = if kind.eq("land")? { lands } else { nonlands };
        if !value.is_truthy()? {
            continue;
        }
        let op = effect.get_item("op")?;
        let fields = if op.eq("mana")? {
            Some(vec!["amount"])
        } else if op.eq(PUMP)? {
            Some(vec!["power", "toughness"])
        } else if op.eq("life")? {
            Some(vec!["delta"])
        } else {
            None
        };
        if let Some(fields) = fields {
            let next = PyDict::new(py);
            next.call_method1("update", (&effect,))?;
            for key in fields {
                next.set_item(key, value)?;
            }
            if op.eq("life")? {
                next.set_item("source", "$source")?;
            }
            effects.push(host.call("FrozenMap", &next.into_any())?);
        } else {
            effects.extend(values(
                &host
                    .get("quantity_followup_from_count")?
                    .call1((effect, value))?
                    .getattr("effects")?,
            )?);
        }
    }
    effects.push(host.call(
        "FrozenMap",
        &wire!(py,"op"=>"draw_each_player","count"=>1).into_any(),
    )?);
    host.get("CommittedQuantityFollowup")?
        .call1((PyTuple::new(py, effects)?,))
}

#[pyfunction]
fn reveal_all_node_capabilities<'py>(
    effects: &Object<'py>,
    target: &Object<'py>,
    mechanics: &Object<'py>,
    namespace: &Namespace<'py>,
) -> PyResult<Object<'py>> {
    let host = Host(namespace);
    let py = host.py();
    let args = wire!(py,"effects"=>effects,"target_schema"=>target,"mechanic_ids"=>mechanics);
    if effects.len()? == 2 && is_scry_land_choice(&effects.get_item(1)?)? {
        return host
            .get("scry_revealed_land_or_draw_capabilities")?
            .call((), Some(&args));
    }
    if mechanics.contains(host.get("REVEALED_CREATURE_MECHANIC")?)? {
        return host
            .get("scry_revealed_creature_capabilities")?
            .call((), Some(&args));
    }
    if !target.is_none() || effects.len()? != 1 || !mechanics.contains(REVEAL_ALL_MECHANIC)? {
        return Ok(PyTuple::empty(py).into_any());
    }
    match host
        .get("RevealedLibraryTopSpec")?
        .call_method1("from_effect", (effects.get_item(0)?,))
    {
        Ok(spec) => spec.getattr("capability_dependencies"),
        Err(error) if narrow_failure(&error, py) => Ok(PyTuple::empty(py).into_any()),
        Err(error) => Err(error),
    }
}

#[pyfunction]
fn closed_reveal_all_program<'py>(
    program: &Object<'py>,
    namespace: &Namespace<'py>,
) -> PyResult<bool> {
    let required = reveal_all_node_capabilities(
        &program.getattr("effects")?,
        &program.getattr("target_schema")?,
        &program.getattr("coverage")?,
        namespace,
    )?;
    if !required.is_truthy()? {
        return Ok(false);
    }
    let declared = program.getattr("capability_dependencies")?;
    for value in required.try_iter()? {
        if !declared.contains(value?)? {
            return Ok(false);
        }
    }
    Ok(true)
}

#[pyfunction]
fn revealed_placement_options<'py>(
    spec: &Object<'py>,
    row: &Object<'py>,
    after_entry: bool,
    entry_possible: bool,
) -> PyResult<Bound<'py, PyTuple>> {
    let optional = spec.getattr("entry_optional")?.is_truthy()?;
    let fallback = spec.getattr("fallback")?;
    let options: &[&str] = if after_entry || (optional && !entry_possible) {
        &["put_on_bottom", "keep"]
    } else if spec
        .call_method1("matches", (row.getattr("types")?,))?
        .is_truthy()?
    {
        if optional {
            &["put_onto_battlefield", "put_on_bottom", "keep"]
        } else {
            &["put_onto_battlefield"]
        }
    } else if fallback.eq("hand")? {
        &["put_into_hand"]
    } else if fallback.eq("draw")? {
        &["draw"]
    } else if fallback.eq("optional_bottom")? {
        &["put_on_bottom", "keep"]
    } else {
        &["put_into_graveyard"]
    };
    PyTuple::new(spec.py(), options)
}

#[pyfunction]
fn revealed_top_requires_draw(spec: &Object<'_>) -> PyResult<bool> {
    spec.getattr("fallback")?.eq("draw")
}

#[pyfunction]
fn native_revealed_entry_effect<'py>(
    actor: &Object<'py>,
    identity: &Object<'py>,
    tapped: bool,
) -> PyResult<Namespace<'py>> {
    let result = wire!(actor.py(),"op"=>ENTER_ONE,"player"=>actor,"revealed_card"=>identity.call_method0("to_dict")?);
    if tapped {
        result.set_item("entry_tapped", true)?;
    }
    Ok(result)
}

#[pyfunction]
fn native_revealed_draw_effect<'py>(actor: &Object<'py>) -> PyResult<Namespace<'py>> {
    Ok(wire!(actor.py(),"op"=>"draw","player"=>actor,"count"=>1,"private"=>true))
}

#[pyfunction]
fn revealed_entry_tapped(
    effect: &Object<'_>,
    has_source: bool,
    operation: &str,
    warp_binding: &str,
) -> PyResult<bool> {
    let tapped = effect.contains("entry_tapped")?;
    if !has_source
        || !optional(effect, "op")?.eq(operation)?
        || !effect.contains("player")?
        || !effect.contains("revealed_card")?
    {
        return Err(invalid(
            "Revealed-card entry requires its resolving controller and reveal",
        ));
    }
    let allowed = PySet::new(
        effect.py(),
        [
            "op",
            "player",
            "revealed_card",
            "entry_tapped",
            "_aura_target_ref",
            "_replacement_selections",
            warp_binding,
        ],
    )?;
    for name in effect.try_iter()? {
        if !allowed.contains(name?)? {
            return Err(invalid("Revealed-card entry has unowned fields"));
        }
    }
    if tapped {
        let marker = effect.get_item("entry_tapped")?;
        if !marker.is_exact_instance_of::<PyBool>()
            || !marker.is_truthy()?
            || effect.contains(warp_binding)?
        {
            return Err(invalid(
                "Revealed-card entry requires its exact tapped marker",
            ));
        }
    }
    Ok(tapped)
}

// This reveal never draws. The original attack supplies the player, and
// the resolving instruction reads exactly one current library object.
const DEFENDER_LAND_VERSION: i64 = 62;
const DEFENDER: &str = "$context.defending_player";
const DEFENDER_LAND_TEXT: &str = concat!(
    "defending player reveals the top card of their library. ",
    "if it's a land card, that player puts it into their hand."
);

#[pyfunction]
fn defending_land_template<'py>(
    py: Python<'py>,
    material: &str,
) -> PyResult<Option<Namespace<'py>>> {
    let normalized = material.split_whitespace().collect::<Vec<_>>().join(" ");
    if normalized.replace('’', "'").to_ascii_lowercase() != DEFENDER_LAND_TEXT {
        return Ok(None);
    }
    Ok(Some(wire!(py,
        "op" => "fixed_library_selection",
        "schema_version" => DEFENDER_LAND_VERSION,
        "player" => DEFENDER
    )))
}

#[pyfunction]
fn validate_defending_land(effect: &Object<'_>, player: &str) -> PyResult<()> {
    if !fields(effect, &["op", "schema_version", "player"])? {
        return Err(invalid("Expected one defending-player land reveal"));
    }
    let version = effect.get_item("schema_version")?;
    if !version.is_exact_instance_of::<PyInt>()
        || !version.eq(DEFENDER_LAND_VERSION)?
        || !effect.get_item("op")?.eq("fixed_library_selection")?
        || !effect
            .get_item("player")?
            .is_exact_instance_of::<PyString>()
        || !effect.get_item("player")?.eq(player)?
        || (player != DEFENDER && (player.is_empty() || player.starts_with('$')))
    {
        return Err(invalid("The original attack must supply the library owner"));
    }
    Ok(())
}

#[pyfunction]
fn defending_land_owner(
    actor: &str,
    controller: &str,
    defender: &str,
    player: &str,
    event: &str,
    resolving: bool,
    targeted: bool,
) -> PyResult<()> {
    if actor != defender
        || defender == controller
        || defender != player
        || player.starts_with('$')
        || player.is_empty()
        || event != "creature.attacks"
        || !resolving
        || targeted
    {
        return Err(invalid(
            "Expected the single original defender of an untargeted attack",
        ));
    }
    Ok(())
}

#[pyfunction]
fn defending_land_intents<'py>(
    row: &Object<'py>,
    seat: &str,
    label: &str,
    stack: &str,
    namespace: &Namespace<'py>,
) -> PyResult<Bound<'py, PyTuple>> {
    let host = Host(namespace);
    let py = row.py();
    if !row.getattr("owner")?.eq(seat)? {
        return Err(invalid(
            "Revealed card is not owned by the defending player",
        ));
    }
    let options = wire!(py, "public" => true, "announce_public_top" => true);
    let reveal = host.get("RevealLibraryCardsIntent")?.call(
        (seat, seat, seat, (row.getattr("ref")?,), label),
        Some(&options),
    )?;
    let mut intents = vec![reveal];
    if row.getattr("types")?.contains("land")? {
        let options = wire!(py, "reason" => label, "stack_ref" => stack, "take" => true);
        intents.push(
            host.get("_public_top_destination_intent")?
                .call((seat, row), Some(&options))?,
        );
    }
    PyTuple::new(py, intents)
}

pub(crate) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add("DEFENDER_LAND_VERSION", DEFENDER_LAND_VERSION)?;
    module.add_function(wrap_pyfunction!(defending_land_template, module)?)?;
    module.add_function(wrap_pyfunction!(validate_defending_land, module)?)?;
    module.add_function(wrap_pyfunction!(defending_land_owner, module)?)?;
    module.add_function(wrap_pyfunction!(defending_land_intents, module)?)?;
    let py = module.py();
    module.add("REVEAL_ONE_TOP_OPERATION", REVEAL_ONE)?;
    module.add("PLACE_REVEALED_TOP_OPERATION", PLACE_ONE)?;
    module.add("ENTER_REVEALED_TOP_OPERATION", ENTER_ONE)?;
    module.add("REVEAL_ONE_TOP_CAPABILITIES", PyTuple::new(py, BASE)?)?;
    module.add("REVEALED_LAND_OR_HAND_CAPABILITY", LAND_OR_HAND)?;
    module.add("SCRY_REVEALED_LAND_OR_DRAW_CAPABILITY", SCRY_LAND_OR_DRAW)?;
    module.add("REVEALED_LAND_OR_HAND_VERSION", 2)?;
    module.add("REVEALED_LAND_OR_DRAW_VERSION", 3)?;
    module.add("REVEAL_TOP_OPERATION", REVEAL_ALL)?;
    module.add("REVEAL_TOP_MECHANIC", REVEAL_ALL_MECHANIC)?;
    module.add("REVEAL_TOP_CAPABILITY", REVEAL_ALL_CAP)?;
    module.add_function(wrap_pyfunction!(revealed_one_version, module)?)?;
    module.add_function(wrap_pyfunction!(revealed_one_caps, module)?)?;
    module.add_function(wrap_pyfunction!(revealed_one_effect, module)?)?;
    module.add_function(wrap_pyfunction!(revealed_one_from_effect, module)?)?;
    module.add_function(wrap_pyfunction!(revealed_one_matches, module)?)?;
    module.add_function(wrap_pyfunction!(is_scry_land_choice, module)?)?;
    module.add_function(wrap_pyfunction!(
        native_scry_reveal_land_capabilities,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(native_scry_reveal_land_runtime, module)?)?;
    module.add_function(wrap_pyfunction!(native_private_placement_template, module)?)?;
    module.add_function(wrap_pyfunction!(native_scry_creature_template, module)?)?;
    module.add_function(wrap_pyfunction!(native_scry_land_template, module)?)?;
    module.add_function(wrap_pyfunction!(
        native_public_reveal_result_template,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(native_public_reveal_template, module)?)?;
    module.add_function(wrap_pyfunction!(reveal_all_validate, module)?)?;
    module.add_function(wrap_pyfunction!(reveal_all_capabilities, module)?)?;
    module.add_function(wrap_pyfunction!(reveal_all_effect, module)?)?;
    module.add_function(wrap_pyfunction!(reveal_all_from_effect, module)?)?;
    module.add_function(wrap_pyfunction!(reveal_all_count_results, module)?)?;
    module.add_function(wrap_pyfunction!(reveal_all_node_capabilities, module)?)?;
    module.add_function(wrap_pyfunction!(closed_reveal_all_program, module)?)?;
    module.add_function(wrap_pyfunction!(revealed_placement_options, module)?)?;
    module.add_function(wrap_pyfunction!(revealed_top_requires_draw, module)?)?;
    module.add_function(wrap_pyfunction!(native_revealed_entry_effect, module)?)?;
    module.add_function(wrap_pyfunction!(native_revealed_draw_effect, module)?)?;
    module.add_function(wrap_pyfunction!(revealed_entry_tapped, module)?)?;
    Ok(())
}
