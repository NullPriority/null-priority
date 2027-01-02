//! Compiler and codec boundary for closed spells with an original cast condition.

use pyo3::exceptions::{PyKeyError, PyNameError, PyOverflowError, PyTypeError, PyValueError};
use pyo3::prelude::*;
use pyo3::types::{PyBool, PyDict, PyInt, PyList, PySlice, PyString, PyTuple};

const FLAGS: i32 = 2;
const PRIVATE_SEARCH: &str = concat!(
    "search your library for a card and put that card into your hand. if this spell was cast from a graveyard, ",
    "instead search your library for two cards and put those cards into your hand. then shuffle.",
);
const CONTROLLED_COPY: &str = "copy target instant or sorcery spell you control.";
const DOUBLE_COPY: &str =
    "copy that spell twice instead. you may choose new targets for the copies.";
const ORIGIN_CLAUSE: &str = r"If this spell was cast from (?P<origin>a graveyard|exile), ";
const NONHAND_TAKE_ALL: &str = concat!(
    " If this spell was cast from anywhere other than your hand, ",
    "put each of those cards into your hand instead.",
);
const PRIVATE_ONE: &str = concat!(
    "Look at the top three cards of your library. Put one of those cards into your hand ",
    "and the rest on the bottom of your library in any order.",
);
const PRIVATE_ALL: &str =
    "Look at the top three cards of your library. Put each of those cards into your hand.";
const MAIN_PHASE_CLAUSE: &str = r"(?:Addendum — )?If you cast this spell during your main phase, ";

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

    fn call(&self, name: &str, value: &Object<'py>) -> PyResult<Object<'py>> {
        self.get(name)?.call1((value,))
    }

    fn pattern(
        &self,
        pattern: &str,
        text: &Object<'py>,
        method: &str,
    ) -> PyResult<Option<Object<'py>>> {
        let matched = self
            .get("_regex_compile")?
            .call1((pattern, FLAGS))?
            .call_method1(method, (text,))?;
        Ok((!matched.is_none()).then_some(matched))
    }

    fn number_pattern(&self) -> PyResult<String> {
        self.get("FIXED_COUNT_PATTERN")?.extract()
    }
}

fn folded(value: &Object<'_>) -> PyResult<String> {
    value.call_method0("casefold")?.extract()
}

fn group(matched: &Object<'_>, name: &str) -> PyResult<String> {
    matched.get_item(name)?.extract()
}

fn slice<'py>(value: &Object<'py>, start: isize, end: isize) -> PyResult<Object<'py>> {
    value.get_item(PySlice::new(value.py(), start, end, 1))
}

fn split_clause<'py>(
    text: &Object<'py>,
    matched: &Object<'py>,
) -> PyResult<(Object<'py>, Object<'py>)> {
    let len = isize::try_from(text.len()?)
        .map_err(|_| PyOverflowError::new_err("Cast-condition source span is too large"))?;
    let left = slice(text, 0, matched.call_method0("start")?.extract()?)?.call_method0("strip")?;
    let right = slice(text, matched.call_method0("end")?.extract()?, len)?;
    Ok((left, right))
}

fn capitalize_first<'py>(body: &Object<'py>) -> PyResult<Object<'py>> {
    let len = isize::try_from(body.len()?)
        .map_err(|_| PyOverflowError::new_err("Cast-condition source span is too large"))?;
    let first = slice(body, 0, 1)?.call_method0("upper")?;
    first.call_method1("__add__", (slice(body, 1, len)?,))
}

fn collect<'py>(value: &Object<'py>) -> PyResult<Vec<Object<'py>>> {
    value.try_iter()?.collect()
}

fn mechanics_join<'py>(py: Python<'py>, groups: &[&Object<'py>]) -> PyResult<Object<'py>> {
    let result = PyDict::new(py);
    for group in groups {
        for term in group.try_iter()? {
            result.set_item(term?, py.None())?;
        }
    }
    Ok(PyTuple::new(py, result.keys().iter())?.into_any())
}

fn dictionary<'py>(py: Python<'py>, value: &Object<'py>) -> PyResult<Namespace<'py>> {
    let result = PyDict::new(py);
    result.call_method1("update", (value,))?;
    Ok(result)
}

fn list<'py>(value: &Object<'py>) -> PyResult<Object<'py>> {
    value.py().get_type::<PyList>().call1((value,))
}

struct Compiled<'py> {
    id: Object<'py>,
    effects: Object<'py>,
    target: Object<'py>,
    mechanics: Object<'py>,
}

impl<'py> Compiled<'py> {
    fn from(value: &Object<'py>) -> PyResult<Option<Self>> {
        let id = value.get_item(0)?;
        if id.is_none() {
            return Ok(None);
        }
        Ok(Some(Self {
            id,
            effects: value.get_item(1)?,
            target: value.get_item(2)?,
            mechanics: value.get_item(3)?,
        }))
    }

    fn compile(compiler: &Object<'py>, text: impl IntoPyObject<'py>) -> PyResult<Option<Self>> {
        Self::from(&compiler.call1((text,))?)
    }

    fn one(&self, op: &str) -> PyResult<bool> {
        Ok(self.effects.len()? == 1
            && self
                .effects
                .get_item(0)?
                .call_method1("get", ("op",))?
                .eq(op)?)
    }

    fn same_scope(&self, other: &Self) -> PyResult<bool> {
        Ok(self.target.eq(&other.target)? && self.mechanics.eq(&other.mechanics)?)
    }
}

fn closed_search<'py>(
    host: &Host<'_, 'py>,
    subject: &str,
    pronoun: &str,
) -> PyResult<Option<Compiled<'py>>> {
    let text =
        format!("Search your library for {subject}, put {pronoun} into your hand, then shuffle.");
    let compiled = host
        .get("fixed_counted_library_search_effect_template")?
        .call1((text,))?
        .call_method0("compiled")?;
    Compiled::from(&compiled)
}

fn fixed_graveyard_results<'py>(
    host: &Host<'_, 'py>,
    base: &Object<'py>,
    tail: &Object<'py>,
    compiler: &Object<'py>,
) -> PyResult<Option<(Compiled<'py>, Compiled<'py>)>> {
    let Some(normal) = Compiled::compile(compiler, base)? else {
        return Ok(None);
    };
    if normal.effects.len()? != 1 {
        return Ok(None);
    }
    let counts = host.number_pattern()?;
    let token = host.pattern(
        &format!(r"create (?P<count>{counts}) of those tokens instead\."),
        tail,
        "fullmatch",
    )?;
    let counter = host.pattern(
        &format!(r"put (?P<count>{counts}) \+1/\+1 counters on that creature instead\."),
        tail,
        "fullmatch",
    )?;
    let alternative = if let Some(token) = token
        && normal.target.is_none()
        && normal.one("create_token")?
    {
        let effect = dictionary(host.py(), &normal.effects.get_item(0)?)?;
        effect.set_item(
            "quantity",
            host.call("fixed_number", &token.get_item("count")?)?,
        )?;
        Some(Compiled {
            id: normal.id.clone(),
            effects: PyTuple::new(host.py(), [effect])?.into_any(),
            target: normal.target.clone(),
            mechanics: normal.mechanics.clone(),
        })
    } else if let Some(counter) = counter
        && !normal.target.is_none()
        && normal.one("place_counters")?
    {
        Compiled::compile(
            compiler,
            format!(
                "Put {} +1/+1 counters on target creature.",
                group(&counter, "count")?
            ),
        )?
    } else {
        None
    };
    if let Some(alternative) = alternative
        && alternative.same_scope(&normal)?
    {
        return Ok(Some((normal, alternative)));
    }
    Ok(None)
}

fn exile_damage_results<'py>(
    host: &Host<'_, 'py>,
    base: &Object<'py>,
    tail: &Object<'py>,
    name: &Object<'py>,
    compiler: &Object<'py>,
) -> PyResult<Option<(Compiled<'py>, Compiled<'py>)>> {
    let Some(matched) = host.pattern(r"it deals (?P<amount>[1-9][0-9]*) damage to each opponent and each creature they control instead\.", tail, "fullmatch")? else { return Ok(None); };
    let normal = Compiled::compile(compiler, base)?;
    let qualified = Compiled::compile(
        compiler,
        format!(
            "{} deals {} damage to each opponent and each creature they control.",
            name.extract::<String>()?,
            group(&matched, "amount")?
        ),
    )?;
    if let (Some(normal), Some(qualified)) = (normal, qualified)
        && normal.target.is_none()
        && normal.same_scope(&qualified)?
        && normal.effects.len()? == 1
        && qualified.effects.len()? == 1
    {
        return Ok(Some((normal, qualified)));
    }
    Ok(None)
}

fn wrapper<'py>(
    host: &Host<'_, 'py>,
    version: &Object<'py>,
    condition: &Object<'py>,
    fact: &Object<'py>,
    base: &Compiled<'py>,
    effects: &Object<'py>,
    mechanics: &Object<'py>,
) -> PyResult<Namespace<'py>> {
    let py = host.py();
    let payload = PyDict::new(py);
    payload.set_item("op", host.get("RESOLUTION_CONDITION_OPERATION")?)?;
    payload.set_item("schema_version", version)?;
    payload.set_item("player", "$controller")?;
    payload.set_item("condition", condition.call_method0("to_dict")?)?;
    payload.set_item("cast_fact", fact)?;
    payload.set_item("prefix_mechanic_ids", PyList::empty(py))?;
    payload.set_item("effects", host.call("deepcopy", &list(effects)?)?)?;
    payload.set_item("mechanic_ids", list(mechanics)?)?;
    payload.set_item(
        "otherwise_effects",
        host.call("deepcopy", &list(&base.effects)?)?,
    )?;
    payload.set_item("otherwise_mechanic_ids", list(&base.mechanics)?)?;
    Ok(payload)
}

fn recognized<'py>(
    result: PyResult<Object<'py>>,
    py: Python<'py>,
) -> PyResult<Option<Object<'py>>> {
    match result {
        Ok(value) => Ok(Some(value)),
        Err(error)
            if error.is_instance_of::<PyTypeError>(py)
                || error.is_instance_of::<PyValueError>(py)
                || error.is_instance_of::<PyKeyError>(py) =>
        {
            Ok(None)
        }
        Err(error) => Err(error),
    }
}

fn instruction<'py>(
    host: &Host<'_, 'py>,
    template: &str,
    effect: Namespace<'py>,
    target: &Object<'py>,
    mechanics: &Object<'py>,
) -> PyResult<Object<'py>> {
    let py = host.py();
    let mut ids = vec![host.get("RESOLUTION_CONDITION_MECHANIC")?];
    ids.extend(collect(mechanics)?);
    Ok(PyTuple::new(
        py,
        [
            PyString::new(py, template).into_any(),
            PyTuple::new(py, [effect])?.into_any(),
            host.call("deepcopy", target)?,
            PyTuple::new(py, ids)?.into_any(),
        ],
    )?
    .into_any())
}

fn origin_instruction<'py>(
    host: &Host<'_, 'py>,
    version: &Object<'py>,
    normal: &Compiled<'py>,
    other: &Compiled<'py>,
    template: &str,
) -> PyResult<Option<Object<'py>>> {
    let origin = host.get("CAST_ORIGIN_BY_VERSION")?.get_item(version)?;
    let condition = host.get("CastOriginCondition")?.call1((origin,))?;
    let effect = wrapper(
        host,
        version,
        &condition,
        &host.get("CAST_ORIGIN_REFERENCE")?,
        normal,
        &other.effects,
        &other.mechanics,
    )?;
    if recognized(
        host.get("validate_cast_origin_replacement")?
            .call1((&effect,)),
        host.py(),
    )?
    .is_none()
    {
        return Ok(None);
    }
    Ok(Some(instruction(
        host,
        template,
        effect,
        &normal.target,
        &other.mechanics,
    )?))
}

fn exile_prevention<'py>(
    host: &Host<'_, 'py>,
    base: &Object<'py>,
    tail: &Object<'py>,
    compiler: &Object<'py>,
) -> PyResult<Option<Object<'py>>> {
    if !tail.is_truthy()? {
        return Ok(None);
    }
    let normal = Compiled::compile(compiler, base)?;
    let bonus = Compiled::compile(compiler, capitalize_first(tail)?)?;
    let (Some(normal), Some(bonus)) = (normal, bonus) else {
        return Ok(None);
    };
    if !normal.target.is_none()
        || !bonus.target.is_none()
        || normal.effects.len()? != 1
        || !bonus.one("create_damage_prevention_shield")?
    {
        return Ok(None);
    }
    let py = host.py();
    let alternate = Compiled {
        id: normal.id.clone(),
        target: normal.target.clone(),
        effects: PyTuple::new(
            py,
            [normal.effects.get_item(0)?, bonus.effects.get_item(0)?],
        )?
        .into_any(),
        mechanics: mechanics_join(py, &[&normal.mechanics, &bonus.mechanics])?,
    };
    origin_instruction(
        host,
        &host.get("EXILE_CAST_ADDITIVE_PREVENTION_VERSION")?,
        &normal,
        &alternate,
        "fixed-exile-cast-prevention-addendum-v1",
    )
}

fn graveyard_compiler<'py>(
    host: &Host<'_, 'py>,
    text: &Object<'py>,
    name: &Object<'py>,
    compiler: &Object<'py>,
) -> PyResult<Option<Object<'py>>> {
    let text = text.call_method0("strip")?;
    if text
        .cast::<PyString>()?
        .to_str()?
        .strip_suffix(NONHAND_TAKE_ALL)
        == Some(PRIVATE_ONE)
    {
        let Some(normal) = Compiled::compile(compiler, PRIVATE_ONE)? else {
            return Ok(None);
        };
        let Some(other) = Compiled::compile(compiler, PRIVATE_ALL)? else {
            return Ok(None);
        };
        if !normal.target.is_none() || !normal.same_scope(&other)? {
            return Ok(None);
        }
        let version = host
            .get("CastOriginCondition")?
            .getattr("nonhand_selection_version")?;
        return origin_instruction(
            host,
            &version,
            &normal,
            &other,
            "nonhand-cast-private-selection-v1",
        );
    }
    let Some(marker) = host.pattern(ORIGIN_CLAUSE, &text, "search")? else {
        return Ok(None);
    };
    let mut version = "GRAVEYARD_CAST_REPLACEMENT_VERSION";
    let mut template = "fixed-graveyard-cast-replacement-v1";
    let results = if folded(&text)? == PRIVATE_SEARCH {
        closed_search(host, "a card", "that card")?.zip(closed_search(
            host,
            "two cards",
            "those cards",
        )?)
    } else {
        let (normal, tail) = split_clause(&text, &marker)?;
        if !normal.call_method1("endswith", (".",))?.is_truthy()? {
            return Ok(None);
        }
        let body = folded(&tail)?;
        if folded(&marker.get_item("origin")?)? == "exile" {
            if let Some(effect) = exile_prevention(host, &normal, &tail, compiler)? {
                return Ok(Some(effect));
            }
            version = "EXILE_CAST_REPLACEMENT_VERSION";
            template = "fixed-exile-cast-opponent-damage-v1";
            exile_damage_results(host, &normal, &tail, name, compiler)?
        } else if folded(&normal)? == CONTROLLED_COPY && body == DOUBLE_COPY {
            version = "GRAVEYARD_CAST_COPY_REPLACEMENT_VERSION";
            template = "fixed-graveyard-cast-stack-copies-v1";
            let text = format!(
                "{} You may choose new targets for the copy.",
                normal.extract::<String>()?
            );
            let Some(base) = Compiled::compile(compiler, text)? else {
                return Ok(None);
            };
            if base.effects.len()? != 1 || base.target.is_none() {
                return Ok(None);
            }
            let copied = host.call("deepcopy", &base.effects.get_item(0)?)?;
            let second = host.call("deepcopy", &base.effects.get_item(0)?)?;
            let alt = Compiled {
                id: base.id.clone(),
                effects: PyTuple::new(host.py(), [copied, second])?.into_any(),
                target: base.target.clone(),
                mechanics: base.mechanics.clone(),
            };
            Some((base, alt))
        } else if host.get("GRAVEYARD_REANIMATION_COPY_CLAUSE")?.eq(body)? {
            version = "GRAVEYARD_REANIMATION_COPY_VERSION";
            template = "fixed-graveyard-cast-reanimation-optional-copy-v1";
            let Some(base) = Compiled::compile(compiler, &normal)? else {
                return Ok(None);
            };
            if base.effects.len()? != 1
                || !host
                    .call("is_graveyard_reanimation_copy_target", &base.target)?
                    .is_truthy()?
            {
                return Ok(None);
            }
            let args = PyDict::new(host.py());
            args.set_item("controller", "$controller")?;
            args.set_item("stack", "$stack")?;
            let copy = host
                .get("optional_resolving_source_copy")?
                .call((), Some(&args))?;
            let alt = Compiled {
                id: base.id.clone(),
                effects: PyTuple::new(host.py(), [base.effects.get_item(0)?, copy])?.into_any(),
                target: base.target.clone(),
                mechanics: base.mechanics.clone(),
            };
            Some((base, alt))
        } else {
            fixed_graveyard_results(host, &normal, &tail, compiler)?
        }
    };
    let Some((normal, other)) = results else {
        return Ok(None);
    };
    origin_instruction(host, &host.get(version)?, &normal, &other, template)
}

#[pyfunction]
fn cast_origin_spell_template<'py>(
    text: &Object<'py>,
    name: &Object<'py>,
    compiler: &Object<'py>,
    namespace: &Namespace<'py>,
) -> PyResult<Option<Object<'py>>> {
    graveyard_compiler(&Host(namespace), text, name, compiler)
}

fn main_alternate_text<'py>(
    host: &Host<'_, 'py>,
    base: &str,
    tail: &Object<'py>,
    source: &Object<'py>,
) -> PyResult<Option<String>> {
    let same =
        r"that creature gets (?P<bonus>\+[1-9][0-9]*/\+[1-9][0-9]*) until end of turn instead\.";
    if let Some(found) = host.pattern(same, tail, "fullmatch")?
        && base.starts_with("target creature gets ")
    {
        return Ok(Some(format!(
            "Target creature gets {} until end of turn.",
            group(&found, "bonus")?
        )));
    }
    let count = host.number_pattern()?;
    let discard =
        format!(r"instead that player draws four cards, then discards (?P<count>{count}) cards\.");
    if let Some(found) = host.pattern(&discard, tail, "fullmatch")?
        && base.starts_with("target player draws four cards, then discards ")
    {
        return Ok(Some(format!(
            "Target player draws four cards, then discards {} cards.",
            group(&found, "count")?
        )));
    }
    let name: String = source.extract()?;
    let damage = r"it deals (?P<amount>[1-9][0-9]*) damage instead\.";
    if let Some(found) = host.pattern(damage, tail, "fullmatch")?
        && base.ends_with(" damage to target tapped creature.")
    {
        return Ok(Some(format!(
            "{name} deals {} damage to target tapped creature.",
            group(&found, "amount")?
        )));
    }
    let escaped: String = host.call("_regex_escape", source)?.extract()?;
    let global = format!(
        r"{escaped} deals (?P<amount>[1-9][0-9]*) damage to each creature and each player instead\."
    );
    if let Some(found) = host.pattern(&global, tail, "fullmatch")?
        && base.ends_with(" damage to each creature and each player.")
    {
        return Ok(Some(format!(
            "{name} deals {} damage to each creature and each player.",
            group(&found, "amount")?
        )));
    }
    Ok(None)
}

fn main_phase_instruction<'py>(
    host: &Host<'_, 'py>,
    base: &Compiled<'py>,
    effects: &Object<'py>,
    mechanics: &Object<'py>,
    version: &str,
    template: &str,
) -> PyResult<Option<Object<'py>>> {
    let condition = host.get("MainPhaseCastCondition")?.call0()?;
    let effect = wrapper(
        host,
        &host.get(version)?,
        &condition,
        &host.get("MAIN_PHASE_CAST_REFERENCE")?,
        base,
        effects,
        mechanics,
    )?;
    let Some(check) = recognized(
        host.get("validate_main_phase_cast_replacement")?
            .call1((&effect,)),
        host.py(),
    )?
    else {
        return Ok(None);
    };
    let target = check.get_item(2)?;
    if !base.target.eq(&target)? {
        return Ok(None);
    }
    Ok(Some(instruction(
        host, template, effect, &target, mechanics,
    )?))
}

fn main_phase_literal_pair<'py>(
    compiler: &Object<'py>,
    first: impl IntoPyObject<'py>,
    second: impl IntoPyObject<'py>,
) -> PyResult<Option<(Compiled<'py>, Compiled<'py>)>> {
    let normal = Compiled::compile(compiler, first)?;
    let alternate = Compiled::compile(compiler, second)?;
    Ok(normal.zip(alternate))
}

fn main_preparation<'py>(
    host: &Host<'_, 'py>,
    base: &str,
    tail: &str,
    compiler: &Object<'py>,
) -> PyResult<Option<Object<'py>>> {
    let (normal, alternate) = match (base, tail) {
        ("draw three cards.", "instead scry 3, then draw three cards.") => {
            ("Draw three cards.", "Scry 3, then draw three cards.")
        }
        (
            "choose target creature you control and target creature you don't control.",
            "the creature you control gets +1/+1 until end of turn. then those creatures fight each other.",
        ) => (
            "Target creature you control fights target creature you don't control.",
            "Target creature you control gets +1/+1 until end of turn. It fights target creature you don't control.",
        ),
        _ => return Ok(None),
    };
    let Some((normal, alternate)) = main_phase_literal_pair(compiler, normal, alternate)? else {
        return Ok(None);
    };
    if !normal.target.eq(&alternate.target)? {
        return Ok(None);
    }
    main_phase_instruction(
        host,
        &normal,
        &alternate.effects,
        &alternate.mechanics,
        "MAIN_PHASE_CAST_PREPARATION_VERSION",
        "fixed-main-phase-cast-preparation-v1",
    )
}

fn main_additive<'py>(
    host: &Host<'_, 'py>,
    base: &Object<'py>,
    tail: &Object<'py>,
    compiler: &Object<'py>,
) -> PyResult<Option<Object<'py>>> {
    let cohort = host
        .get("_creature_cohort_addendum_template")?
        .call1((base, tail))?;
    if cohort.is_truthy()? {
        return Ok(Some(cohort));
    }
    let tail_lower = folded(tail)?;
    let bonus = match tail_lower.as_str() {
        "you gain 2 life." => Some("You gain 2 life."),
        "draw a card." => Some("Draw a card."),
        "that creature gains flying until end of turn." => {
            Some("Target creature gains flying until end of turn.")
        }
        _ => None,
    };
    let (bonus, untap) = if let Some(bonus) = bonus {
        (bonus, false)
    } else if folded(base)? == "target creature gets -4/-0 until end of turn. draw a card."
        && tail_lower
            == "tap that creature and it doesn't untap during its controller's next untap step."
    {
        (
            "Tap target creature. It doesn't untap during its controller's next untap step.",
            true,
        )
    } else {
        return Ok(None);
    };
    let Some((base, bonus)) = main_phase_literal_pair(compiler, base, bonus)? else {
        return Ok(None);
    };
    if untap {
        if !base.target.eq(&bonus.target)? {
            return Ok(None);
        }
    } else if base.effects.len()? != 1
        || bonus.effects.len()? != 1
        || !bonus.target.is_none() && !bonus.target.eq(&base.target)?
    {
        return Ok(None);
    }
    let ids = mechanics_join(host.py(), &[&base.mechanics, &bonus.mechanics])?;
    let mut effects = collect(&base.effects)?;
    effects.extend(collect(&bonus.effects)?);
    let effects = PyTuple::new(host.py(), effects)?.into_any();
    let (version, template) = if untap {
        (
            "MAIN_PHASE_CAST_UNTAP_VERSION",
            "fixed-main-phase-cast-target-untap-v1",
        )
    } else {
        (
            "MAIN_PHASE_CAST_ADDITIVE_VERSION",
            "fixed-main-phase-cast-addendum-v1",
        )
    };
    main_phase_instruction(host, &base, &effects, &ids, version, template)
}

fn main_discard<'py>(
    host: &Host<'_, 'py>,
    base: &Object<'py>,
    tail: &str,
    compiler: &Object<'py>,
) -> PyResult<Option<Object<'py>>> {
    if folded(base)? != "target player discards two cards."
        || tail != "that player discards four cards instead."
    {
        return Ok(None);
    }
    let Some(base) = Compiled::compile(compiler, base)? else {
        return Ok(None);
    };
    if base.effects.len()? != 1 {
        return Ok(None);
    }
    let effect = dictionary(host.py(), &base.effects.get_item(0)?)?;
    effect.set_item("count", 4)?;
    main_phase_instruction(
        host,
        &base,
        &PyTuple::new(host.py(), [effect])?.into_any(),
        &base.mechanics,
        "MAIN_PHASE_CAST_DISCARD_VERSION",
        "fixed-main-phase-cast-target-discard-v1",
    )
}

fn main_optional_exile<'py>(
    host: &Host<'_, 'py>,
    base: &Object<'py>,
    tail: &str,
    compiler: &Object<'py>,
) -> PyResult<Option<Object<'py>>> {
    if folded(base)? != "exile target artifact or enchantment."
        || tail != "you may exile up to one other target artifact or enchantment."
    {
        return Ok(None);
    }
    let Some(base) = Compiled::compile(compiler, base)? else {
        return Ok(None);
    };
    let py = host.py();
    let exile = host.get("main_phase_exile_instruction")?;
    let ordinary = exile.call1(("$target.0",))?;
    if !base.effects.eq(PyTuple::new(py, [ordinary])?)?
        || !base
            .target
            .eq(host.get("artifact_or_enchantment_exile_schema")?.call0()?)?
        || !base.mechanics.eq(host.get("EXILE_MECHANICS")?)?
    {
        return Ok(None);
    }
    let primary = exile.call1((host.get("PRIMARY_EXILE_REF")?,))?;
    let optional = host
        .get("optional_exile_instruction")?
        .call1((host.get("BONUS_EXILE_REF")?,))?;
    let scoped = Compiled {
        id: base.id,
        effects: PyTuple::new(py, [primary.clone()])?.into_any(),
        target: host
            .get("main_phase_optional_exile_target_schema")?
            .call0()?,
        mechanics: base.mechanics,
    };
    let effects = PyTuple::new(py, [primary, optional])?.into_any();
    main_phase_instruction(
        host,
        &scoped,
        &effects,
        &host.get("OPTIONAL_EXILE_MECHANICS")?,
        "MAIN_PHASE_OPTIONAL_EXILE_VERSION",
        &host
            .get("MAIN_PHASE_OPTIONAL_EXILE_TEMPLATE")?
            .extract::<String>()?,
    )
}

#[pyfunction]
fn main_phase_spell_template<'py>(
    text: &Object<'py>,
    name: &Object<'py>,
    compiler: &Object<'py>,
    namespace: &Namespace<'py>,
) -> PyResult<Option<Object<'py>>> {
    let host = Host(namespace);
    let Some(marker) = host.pattern(MAIN_PHASE_CLAUSE, text, "search")? else {
        return Ok(None);
    };
    let (base, tail) = split_clause(text, &marker)?;
    if !base.call_method1("endswith", (".",))?.is_truthy()? {
        return Ok(None);
    }
    let tail_lower = folded(&tail)?;
    if let Some(result) = main_optional_exile(&host, &base, &tail_lower, compiler)? {
        return Ok(Some(result));
    }
    let base_lower = folded(&base)?;
    if let Some(text) = main_alternate_text(&host, &base_lower, &tail, name)? {
        let Some((normal, alt)) = main_phase_literal_pair(compiler, &base, text)? else {
            return Ok(None);
        };
        if !normal.same_scope(&alt)? {
            return Ok(None);
        }
        return main_phase_instruction(
            &host,
            &normal,
            &alt.effects,
            &alt.mechanics,
            "MAIN_PHASE_CAST_REPLACEMENT_VERSION",
            "fixed-main-phase-cast-replacement-v1",
        );
    }
    if let Some(result) = main_preparation(&host, &base_lower, &tail_lower, compiler)? {
        return Ok(Some(result));
    }
    if let Some(result) = main_discard(&host, &base, &tail_lower, compiler)? {
        return Ok(Some(result));
    }
    if folded(&marker.call_method0("group")?)?.starts_with("addendum") {
        return main_additive(&host, &base, &tail, compiler);
    }
    Ok(None)
}

#[pyfunction]
fn cast_origin_compiler_call<'py>(
    text: &Object<'py>,
    base_name: &Object<'py>,
    compiler: &Object<'py>,
    context: &Namespace<'py>,
    namespace: &Namespace<'py>,
) -> PyResult<Object<'py>> {
    let name = match context.get_item("card_name")? {
        Some(name) if name.is_truthy()? => name,
        _ => base_name.clone(),
    };
    let host = Host(namespace);
    let component = host.get("partial")?.call((compiler,), Some(context))?;
    if let Some(owned) = graveyard_compiler(&host, text, &name, &component)? {
        Ok(owned)
    } else {
        compiler.call((text,), Some(context))
    }
}

macro_rules! wire {
    ($py:expr, $($key:literal => $value:expr),* $(,)?) => {{
        let result = PyDict::new($py);
        $(result.set_item($key, $value)?;)*
        result
    }};
}

fn fail(message: &str) -> PyErr {
    PyValueError::new_err(message.to_owned())
}

fn optional<'py>(value: &Object<'py>, key: &str) -> PyResult<Object<'py>> {
    value.call_method1("get", (key,))
}

fn field_names(value: &Object<'_>, expected: &[&str]) -> PyResult<bool> {
    use pyo3::types::PySet;
    let keys = value.py().get_type::<PySet>().call1((value,))?;
    if keys.len()? != expected.len() {
        return Ok(false);
    }
    for name in expected {
        if !keys.contains(name)? {
            return Ok(false);
        }
    }
    Ok(true)
}

fn mapping(value: &Object<'_>) -> PyResult<bool> {
    let cls = value.py().import("collections.abc")?.getattr("Mapping")?;
    value.is_instance(&cls)
}

fn sequence(value: &Object<'_>) -> bool {
    value.is_instance_of::<PyTuple>() || value.is_instance_of::<PyList>()
}
fn exact_int(value: &Object<'_>) -> bool {
    value.is_exact_instance_of::<PyInt>()
}
fn exact_bool(value: &Object<'_>) -> bool {
    value.is_exact_instance_of::<PyBool>()
}
fn exact_string(value: &Object<'_>) -> PyResult<bool> {
    Ok(value.is_exact_instance_of::<PyString>() && value.is_truthy()?)
}
fn true_value(value: &Object<'_>) -> PyResult<bool> {
    Ok(exact_bool(value) && value.is_truthy()?)
}

fn reference(value: &Object<'_>, original: &str, bound: bool) -> PyResult<bool> {
    if !bound {
        return value.eq(original);
    }
    Ok(exact_string(value)? && !value.call_method1("startswith", ("$",))?.is_truthy()?)
}

fn clean<'py>(host: &Host<'_, 'py>, value: &Object<'py>) -> PyResult<Object<'py>> {
    host.call("thaw_value", &host.get("FrozenMap")?.call1((value,))?)
}

fn equal_tuple(value: &Object<'_>, expected: &[&str]) -> PyResult<bool> {
    Ok(sequence(value)
        && PyTuple::new(value.py(), collect(value)?)?.eq(PyTuple::new(value.py(), expected)?)?)
}

fn mechanic_names(value: &Object<'_>) -> PyResult<bool> {
    if !sequence(value) || !value.is_truthy()? {
        return Ok(false);
    }
    for item in value.try_iter()? {
        if !exact_string(&item?)? {
            return Ok(false);
        }
    }
    Ok(true)
}

fn quantity_only<'py>(old: &Object<'py>, new: &Object<'py>, name: &str) -> PyResult<bool> {
    let first = optional(old, name)?;
    let second = optional(new, name)?;
    if !exact_int(&first)
        || !exact_int(&second)
        || !first.ge(1)?
        || !first.lt(&second)?
        || !second.le(20)?
    {
        return Ok(false);
    }
    let next = dictionary(old.py(), old)?;
    next.set_item(name, second)?;
    next.eq(new)
}

fn validate_result_pair<'py>(
    host: &Host<'_, 'py>,
    normal: &Object<'py>,
    alternate: &Object<'py>,
    bound: bool,
) -> PyResult<()> {
    let op = optional(normal, "op")?;
    if op.eq("create_token")? && quantity_only(normal, alternate, "quantity")? {
        return Ok(());
    }
    if op.eq("place_counters")?
        && optional(normal, "counter")?.eq("+1/+1")?
        && quantity_only(normal, alternate, "amount")?
        && (bound
            || optional(normal, "card")?.eq("$target.0")?
                && optional(normal, "source")?.eq("$source")?)
    {
        return Ok(());
    }
    if op.eq("search")? {
        let factory = host.get("FixedCountedLibrarySearchTemplate")?;
        let empty = host.get("FrozenMap")?.call0()?;
        let first = factory
            .call1((1, false, &empty, "hand", false))?
            .call_method0("effect")?;
        let second = factory
            .call1((2, false, &empty, "hand", false))?
            .call_method0("effect")?;
        if normal.eq(first)? && alternate.eq(second)? {
            return Ok(());
        }
    }
    Err(fail(
        "Graveyard cast replacement requires the same closed result with its alternate quantity",
    ))
}

fn damage_fields(value: &Object<'_>, fourth: &str, bound: bool) -> PyResult<bool> {
    let mut fields = vec!["op", "source", "amount", fourth];
    if bound {
        fields.push("source_snapshot");
    }
    field_names(value, &fields)
}

fn validate_exile_damage<'py>(
    host: &Host<'_, 'py>,
    normal: &Object<'py>,
    alternate: &Object<'py>,
    bound: bool,
) -> PyResult<()> {
    if !damage_fields(normal, "groups", bound)?
        || !normal.get_item("op")?.eq("damage_fixed_set")?
        || !reference(&normal.get_item("source")?, "$source", bound)?
        || (bound && !mapping(&normal.get_item("source_snapshot")?)?)
        || !quantity_only(normal, alternate, "amount")?
        || !normal
            .get_item("groups")?
            .eq(host.get("_EXILE_DAMAGE_GROUPS")?)?
    {
        return Err(fail(
            "Exile cast replacement preserves its single source and exact opponent damage set",
        ));
    }
    Ok(())
}

fn validate_stack_copies<'py>(
    normal: &Object<'py>,
    alternate: &[Object<'py>],
    bound: bool,
) -> PyResult<()> {
    let target = optional(normal, "stack")?;
    let expected = wire!(normal.py(), "op"=>"copy_stack_item", "stack"=>&target);
    if !reference(&target, "$target.0", bound)? || !normal.eq(expected)? {
        return Err(fail(
            "The two copies require exactly the same original stack target and retarget policy",
        ));
    }
    for value in alternate {
        if !value.eq(normal)? {
            return Err(fail(
                "The two copies require exactly the same original stack target and retarget policy",
            ));
        }
    }
    Ok(())
}

fn use_version<'py>(host: &Host<'_, 'py>, version: &Object<'py>, name: &str) -> PyResult<bool> {
    version.eq(host.get(name)?)
}

const WRAPPER_FIELDS: [&str; 10] = [
    "op",
    "schema_version",
    "player",
    "condition",
    "cast_fact",
    "effects",
    "mechanic_ids",
    "otherwise_effects",
    "otherwise_mechanic_ids",
    "prefix_mechanic_ids",
];

fn base_wrapper(effect: &Object<'_>) -> PyResult<bool> {
    if !mapping(effect)?
        || !field_names(effect, &WRAPPER_FIELDS)?
        || !effect.get_item("op")?.eq("apply_if_public_condition")?
        || !exact_int(&effect.get_item("schema_version")?)
    {
        return Ok(false);
    }
    let prefix = effect.get_item("prefix_mechanic_ids")?;
    Ok(sequence(&prefix) && prefix.len()? == 0)
}

fn branch<'py>(effect: &Object<'py>, name: &str) -> PyResult<Option<Vec<Object<'py>>>> {
    let values = effect.get_item(name)?;
    if !sequence(&values) {
        return Ok(None);
    }
    let values = collect(&values)?;
    for value in &values {
        if !mapping(value)? {
            return Ok(None);
        }
    }
    Ok(Some(values))
}

fn match_condition<'py>(effect: &Object<'py>, actual: &Object<'py>) -> PyResult<bool> {
    let declared = effect.get_item("condition")?;
    Ok(declared.eq(actual.call_method0("to_dict")?)?
        && exact_int(&declared.get_item("schema_version")?))
}

fn validate_exile_prevention<'py>(
    host: &Host<'_, 'py>,
    effect: &Object<'py>,
    normal: &Object<'py>,
    bonus: &Object<'py>,
    actor: &Object<'py>,
    bound: bool,
) -> PyResult<()> {
    let expected_normal = ["cr-611-continuous-effects", "indestructible"];
    let expected_bonus = [
        "cr-611-continuous-effects",
        "indestructible",
        "cr-615-prevention-effects",
    ];
    if !equal_tuple(
        &effect.get_item("otherwise_mechanic_ids")?,
        &expected_normal,
    )? || !equal_tuple(&effect.get_item("mechanic_ids")?, &expected_bonus)?
    {
        return Err(fail(
            "The exile cast addendum needs both independently closed rules owners",
        ));
    }
    let normal = clean(host, normal)?;
    let shield = clean(host, bonus)?;
    let query = host.get("ObjectQuerySpec")?;
    let predicate = query.call_method1("from_dict", (optional(&normal, "predicate")?,))?;
    let types = predicate.getattr("types_all")?;
    let py = host.py();
    if !types.eq(PyTuple::empty(py))? && !types.eq(PyTuple::new(py, ["creature"])?)? {
        return Err(fail(
            "The mandatory protection requires its original controller and end-of-turn grant",
        ));
    }
    let options = wire!(py,"zones"=>("battlefield",), "controller"=>actor, "types_all"=>types);
    let expected = wire!(py,"op"=>"modify_all_matching_permanents_until_end_of_turn",
        "predicate"=>predicate.call_method0("canonical_dict")?,"power"=>0,"toughness"=>0,"keywords"=>PyList::new(py,["Indestructible"])?);
    if !predicate.eq(query.call((), Some(&options))?)?
        || !normal.eq(expected)?
        || !exact_int(&normal.get_item("power")?)
        || !exact_int(&normal.get_item("toughness")?)
    {
        return Err(fail(
            "The mandatory protection requires its original controller and end-of-turn grant",
        ));
    }
    let source = optional(&shield, "source")?;
    let expected = wire!(py,"op"=>"create_damage_prevention_shield", "source"=>&source,"subject"=>actor,
        "mode"=>"all", "duration"=>"until_end_of_turn");
    if !reference(&source, "$source", bound)? || !shield.eq(expected)? {
        return Err(fail(
            "The exile cast shield must protect only its controller for the current turn",
        ));
    }
    Ok(())
}

#[pyfunction]
fn validate_origin_cast_wire<'py>(
    effect: &Object<'py>,
    bound: bool,
    namespace: &Namespace<'py>,
) -> PyResult<(Object<'py>, Bound<'py, PyTuple>)> {
    let host = Host(namespace);
    if !base_wrapper(effect)? {
        return Err(fail(
            "Cast origin replacement requires its exact version and complete branches",
        ));
    }
    let version = effect.get_item("schema_version")?;
    let versions = host.get("CAST_ORIGIN_BY_VERSION")?;
    if !versions.contains(&version)? {
        return Err(fail(
            "Cast origin replacement requires its exact version and complete branches",
        ));
    }
    let origin = versions.get_item(&version)?;
    let condition = host.get("CastOriginCondition")?.call1((&origin,))?;
    if !match_condition(effect, &condition)? {
        return Err(fail(
            "Cast origin replacement requires its exact typed condition",
        ));
    }
    let actor = effect.get_item("player")?;
    let fact = effect.get_item("cast_fact")?;
    if bound {
        if !reference(&actor, "$controller", true)? || !exact_bool(&fact) {
            return Err(fail(
                "Graveyard cast replacement requires a bound controller and casting fact",
            ));
        }
    } else if !actor.eq("$controller")? || !fact.eq(host.get("CAST_ORIGIN_REFERENCE")?)? {
        return Err(fail(
            "Graveyard cast replacement must read the resolving spell's origin",
        ));
    }
    let copy = use_version(&host, &version, "GRAVEYARD_CAST_COPY_REPLACEMENT_VERSION")?;
    let reanimation = use_version(&host, &version, "GRAVEYARD_REANIMATION_COPY_VERSION")?;
    let prevention = use_version(&host, &version, "EXILE_CAST_ADDITIVE_PREVENTION_VERSION")?;
    let branch_error = || {
        fail("Cast origin replacement requires the exact complete instructions in both branches")
    };
    let Some(normal) = branch(effect, "otherwise_effects")? else {
        return Err(branch_error());
    };
    let Some(alternate) = branch(effect, "effects")? else {
        return Err(branch_error());
    };
    if normal.len() != 1
        || alternate.len()
            != (if copy || reanimation || prevention {
                2
            } else {
                1
            })
    {
        return Err(branch_error());
    }
    if prevention {
        if !clean(&host, &normal[0])?.eq(clean(&host, &alternate[0])?)? {
            return Err(fail(
                "The exile cast addendum must retain its mandatory instruction before the bonus",
            ));
        }
        validate_exile_prevention(&host, effect, &alternate[0], &alternate[1], &actor, bound)?;
    } else {
        let ids = effect.get_item("mechanic_ids")?;
        let base_ids = effect.get_item("otherwise_mechanic_ids")?;
        if !mechanic_names(&ids)?
            || !sequence(&base_ids)
            || !PyTuple::new(host.py(), collect(&ids)?)?
                .eq(PyTuple::new(host.py(), collect(&base_ids)?)?)?
        {
            return Err(fail(
                "Both cast-origin results must use the same concrete owner",
            ));
        }
        let usual = clean(&host, &normal[0])?;
        let first = clean(&host, &alternate[0])?;
        if origin.eq("nonhand")? {
            if !equal_tuple(&ids, &["fixed-library-selection"])? {
                return Err(branch_error());
            }
            host.get("validate_nonhand_selection")?
                .call1((&usual, &first, &actor))?;
        } else if copy {
            validate_stack_copies(&usual, &alternate, bound)?;
        } else if reanimation {
            let args = wire!(host.py(),"bound"=>bound);
            host.get("validate_graveyard_reanimation_copy_results")?
                .call((usual, effect.get_item("effects")?, actor), Some(&args))?;
        } else if origin.eq("exile")? {
            validate_exile_damage(&host, &usual, &first, bound)?;
        } else {
            validate_result_pair(&host, &usual, &first, bound)?;
        }
    }
    Ok((condition, PyTuple::new(effect.py(), alternate)?))
}

fn kind_is<'py>(wrapper: &Object<'py>, versions: &Object<'py>) -> PyResult<bool> {
    Ok(optional(wrapper, "op")?.eq("apply_if_public_condition")?
        && versions.contains(optional(wrapper, "schema_version")?)?)
}

#[pyfunction]
fn is_main_phase_cast_wire<'py>(effect: &Object<'py>, versions: &Object<'py>) -> PyResult<bool> {
    kind_is(effect, versions)
}

#[pyfunction]
fn needs_main_phase_cast_wire<'py>(
    effect: &Object<'py>,
    versions: &Object<'py>,
    cohort: &str,
) -> PyResult<bool> {
    Ok(kind_is(effect, versions)? || effect.contains(cohort)?)
}

#[pyfunction]
fn actual_origin_cast<'py>(
    item: &Object<'py>,
    version: &Object<'py>,
    versions: &Object<'py>,
) -> PyResult<bool> {
    let expected = versions.get_item(version)?;
    let kind = item.getattr("kind")?;
    if kind.eq("spell_copy")? {
        return Ok(false);
    }
    let origin = optional(&item.getattr("context")?, "cast_origin")?;
    if !kind.eq("spell")? || !exact_string(&origin)? {
        return Err(fail(
            "Cast origin condition requires the actual spell's committed origin",
        ));
    }
    if expected.eq("nonhand")? {
        return match origin.extract::<String>()?.as_str() {
            "hand" => Ok(false),
            "graveyard" | "exile" | "library" | "command" | "outside" => Ok(true),
            _ => Err(fail("Unsupported spell cast origin")),
        };
    }
    origin.eq(expected)
}

#[pyfunction]
fn actual_main_phase_cast<'py>(
    item: &Object<'py>,
    fact_type: &Object<'py>,
    context_field: &str,
) -> PyResult<bool> {
    let kind = item.getattr("kind")?;
    if kind.eq("spell_copy")? {
        return Ok(false);
    }
    if !kind.eq("spell")? {
        return Err(fail("Main-phase condition requires a resolving spell"));
    }
    let fact = fact_type.call_method1(
        "from_dict",
        (optional(&item.getattr("context")?, context_field)?,),
    )?;
    Ok(fact.getattr("own_main_phase")?.is_truthy()?
        && fact.getattr("caster")?.eq(item.getattr("controller")?)?)
}

#[pyfunction]
fn native_sacrifice_with_mana_flashback_price(text: &str) -> bool {
    let material = text.trim().to_ascii_lowercase();
    matches!(
        material.strip_prefix("as an additional cost to cast this spell, sacrifice "),
        Some("a nonland permanent." | "an artifact or creature.")
    )
}

#[pyfunction]
fn cast_fact_validate(caster: &Object<'_>, own: &Object<'_>) -> PyResult<()> {
    if !exact_string(caster)? || !exact_bool(own) {
        return Err(fail(
            "Main-phase cast requires its original caster and recorded timing",
        ));
    }
    Ok(())
}

#[pyfunction]
fn cast_fact_from_event<'py>(class: &Object<'py>, event: &Object<'py>) -> PyResult<Object<'py>> {
    let controller = event.getattr("controller")?;
    let own = controller.eq(event.getattr("active_player")?)? && {
        let phase = event.getattr("phase")?;
        phase.eq("precombat_main")? || phase.eq("postcombat_main")?
    };
    class.call1((controller, own))
}

#[pyfunction]
fn cast_fact_from_wire<'py>(class: &Object<'py>, raw: &Object<'py>) -> PyResult<Object<'py>> {
    if !mapping(raw)? || !field_names(raw, &["schema_version", "caster", "own_main_phase"])? {
        return Err(fail(
            "Main-phase condition requires the actual committed cast fact",
        ));
    }
    let version = raw.get_item("schema_version")?;
    if !exact_int(&version) || !version.eq(1)? {
        return Err(fail(
            "Main-phase condition requires the actual committed cast fact",
        ));
    }
    class.call1((raw.get_item("caster")?, raw.get_item("own_main_phase")?))
}

#[pyfunction]
fn cast_fact_wire<'py>(fact: &Object<'py>) -> PyResult<Namespace<'py>> {
    Ok(
        wire!(fact.py(),"schema_version"=>1,"caster"=>fact.getattr("caster")?,"own_main_phase"=>fact.getattr("own_main_phase")?),
    )
}

#[pyfunction]
fn origin_condition_wire<'py>(
    origin: &Object<'py>,
    version: &Object<'py>,
) -> PyResult<Namespace<'py>> {
    Ok(
        wire!(origin.py(),"kind"=>format!("cast_from_{}",origin.str()?.to_str()?),"schema_version"=>version),
    )
}

#[pyfunction]
fn main_phase_condition_wire(py: Python<'_>) -> PyResult<Namespace<'_>> {
    Ok(wire!(py,"kind"=>"cast_during_own_main_phase","schema_version"=>1))
}

fn creature_target<'py>(host: &Host<'_, 'py>) -> PyResult<Object<'py>> {
    host.get("CREATURE_TARGET")
}

fn controller_draw<'py>(
    py: Python<'py>,
    player: &Object<'py>,
    count: i32,
) -> PyResult<Namespace<'py>> {
    Ok(wire!(py,"op"=>"draw","player"=>player,"count"=>count,"private"=>true))
}

fn target_stats<'py>(
    py: Python<'py>,
    card: &Object<'py>,
    power: i32,
    toughness: i32,
) -> PyResult<Namespace<'py>> {
    Ok(
        wire!(py,"op"=>"modify_stats_until_end_of_turn","card"=>card,"power"=>power,"toughness"=>toughness),
    )
}

fn stat_fields_int(value: &Object<'_>) -> PyResult<bool> {
    Ok(exact_int(&value.get_item("power")?) && exact_int(&value.get_item("toughness")?))
}

fn main_damage<'py>(
    host: &Host<'_, 'py>,
    normal: &Object<'py>,
    alternate: &Object<'py>,
    bound: bool,
) -> PyResult<Object<'py>> {
    let op = normal.get_item("op")?;
    let target = op.eq("damage")?;
    if !damage_fields(normal, if target { "target" } else { "groups" }, bound)?
        || !reference(&normal.get_item("source")?, "$source", bound)?
        || !quantity_only(normal, alternate, "amount")?
        || (bound && !mapping(&normal.get_item("source_snapshot")?)?)
    {
        return Err(fail(
            "Main-phase damage requires the same original source and fixed damage result",
        ));
    }
    if target && reference(&normal.get_item("target")?, "$target.0", bound)? {
        return host.get("_TAPPED_CREATURE_TARGET");
    }
    if op.eq("damage_fixed_set")?
        && normal
            .get_item("groups")?
            .eq(host.get("_ALL_CREATURE_PLAYER_DAMAGE_GROUPS")?)?
    {
        return Ok(host.py().None().into_bound(host.py()));
    }
    Err(fail(
        "Main-phase damage requires the original tapped creature or the fixed all-creature and player set",
    ))
}

fn main_draw_discard<'py>(
    host: &Host<'_, 'py>,
    usual: &[Object<'py>],
    alternate: &[Object<'py>],
    bound: bool,
) -> PyResult<Object<'py>> {
    let first = &usual[0];
    let discard = &usual[1];
    let upgraded = &alternate[1];
    let player = optional(first, "player")?;
    let actor = optional(discard, "actor")?;
    let count = optional(discard, "count")?;
    if !first.eq(&alternate[0])?
        || !first.eq(controller_draw(host.py(), &player, 4)?)?
        || !reference(&player, "$target.0", bound)?
        || !optional(discard, "op")?.eq("choose_cards_apnap")?
        || !optional(discard, "then")?.eq("discard")?
        || !optional(discard, "target")?.eq(&player)?
        || !optional(discard, "players")?.eq(PyList::new(host.py(), [&player])?)?
        || !optional(discard, "zone")?.eq("hand")?
        || !true_value(&optional(discard, "hidden")?)?
        || !reference(&actor, "$controller", bound)?
        || !exact_int(&count)
        || !count.le(3)?
        || !quantity_only(upgraded, discard, "count")?
    {
        return Err(fail(
            "Main-phase draw and discard must preserve the original affected player and private order",
        ));
    }
    host.get("_PLAYER_TARGET")
}

fn main_addendum<'py>(
    host: &Host<'_, 'py>,
    usual: &[Object<'py>],
    alternate: &[Object<'py>],
    player: &Object<'py>,
    bound: bool,
) -> PyResult<Object<'py>> {
    if usual.len() != 1 || alternate.len() != 2 || !usual[0].eq(&alternate[0])? {
        return Err(fail(
            "Addendum must keep its one original instruction before the fixed bonus",
        ));
    }
    let py = host.py();
    let base = &alternate[0];
    let bonus = &alternate[1];
    if base.eq(controller_draw(py, player, 2)?)?
        && bonus.eq(wire!(py,"op"=>"life","player"=>player,"delta"=>2))?
        && exact_int(&base.get_item("count")?)
        && exact_int(&bonus.get_item("delta")?)
    {
        return Ok(py.None().into_bound(py));
    }
    let card = optional(base, "card")?;
    if !reference(&card, "$target.0", bound)? {
        return Err(fail(
            "Targeted Addendum must preserve its originally chosen creature",
        ));
    }
    if base.eq(wire!(py,"op"=>"bounce","card"=>&card))?
        && bonus.eq(controller_draw(py, player, 1)?)?
        && exact_int(&bonus.get_item("count")?)
    {
        return creature_target(host);
    }
    if base.eq(target_stats(py, &card, 2, 2)?)?
        && stat_fields_int(base)?
        && bonus.eq(
            wire!(py,"op"=>"grant_keyword_until_end_of_turn","card"=>card,"keyword"=>"Flying"),
        )?
    {
        return creature_target(host);
    }
    Err(fail(
        "Addendum requires a closed ordered controller or same-creature result",
    ))
}

fn main_prepare<'py>(
    host: &Host<'_, 'py>,
    usual: &[Object<'py>],
    alternate: &[Object<'py>],
    player: &Object<'py>,
    bound: bool,
) -> PyResult<Object<'py>> {
    if usual.len() != 1 || alternate.len() != 2 || !usual[0].eq(&alternate[1])? {
        return Err(fail(
            "Preparation must keep the ordinary instruction after the exact prefix",
        ));
    }
    let py = host.py();
    let prep = &alternate[0];
    let base = &alternate[1];
    if prep.eq(wire!(py,"op"=>"scry","player"=>player,"count"=>3))?
        && base.eq(controller_draw(py, player, 3)?)?
        && exact_int(&prep.get_item("count")?)
        && exact_int(&base.get_item("count")?)
    {
        return Ok(py.None().into_bound(py));
    }
    let fighter = optional(base, "source")?;
    let rival = optional(base, "target")?;
    if !base.eq(
        wire!(py,"op"=>"creature_power_damage","kind"=>"fight","source"=>&fighter,"target"=>&rival,
                     "target_must_be_creature"=>true,"source_lki"=>py.None()),
    )? || !prep.eq(target_stats(py, &fighter, 1, 1)?)?
        || !stat_fields_int(prep)?
        || fighter.eq(&rival)?
        || (!(bound && fighter.is_none()) && !reference(&fighter, "$target.0", bound)?)
        || (!(bound && rival.is_none()) && !reference(&rival, "$target.1", bound)?)
    {
        return Err(fail(
            "Fight preparation must preserve its two original roles and fixed first-creature bonus",
        ));
    }
    host.get("_MAIN_PHASE_FIGHT_TARGET")
}

fn main_untap<'py>(
    host: &Host<'_, 'py>,
    usual: &[Object<'py>],
    alternate: &[Object<'py>],
    player: &Object<'py>,
    bound: bool,
) -> PyResult<Object<'py>> {
    if usual.len() != 2
        || alternate.len() != 4
        || !usual[0].eq(&alternate[0])?
        || !usual[1].eq(&alternate[1])?
    {
        return Err(fail(
            "Untap Addendum must preserve both mandatory original instructions",
        ));
    }
    let py = host.py();
    let debuff = &usual[0];
    let draw = &usual[1];
    let card = optional(debuff, "card")?;
    if !reference(&card, "$target.0", bound)?
        || !debuff.eq(target_stats(py, &card, -4, 0)?)?
        || !stat_fields_int(debuff)?
        || !draw.eq(controller_draw(py, player, 1)?)?
        || !exact_int(&draw.get_item("count")?)
        || !alternate[2].eq(wire!(py,"op"=>"tap","card"=>&card))?
        || !alternate[3].eq(wire!(py,"op"=>"prohibit_next_untap","card"=>card))?
    {
        return Err(fail(
            "Untap Addendum needs its fixed draw, ordered tap, and one next untap for the original creature",
        ));
    }
    creature_target(host)
}

fn main_discard_target<'py>(
    host: &Host<'_, 'py>,
    usual: &[Object<'py>],
    alternate: &[Object<'py>],
    player: &Object<'py>,
    bound: bool,
) -> PyResult<Object<'py>> {
    if usual.len() != 1 || alternate.len() != 1 {
        return Err(fail(
            "Targeted discard scaling requires its one original result",
        ));
    }
    let py = host.py();
    let base = &usual[0];
    let upgraded = &alternate[0];
    let target = optional(base, "target")?;
    if !optional(base, "op")?.eq("choose_cards_apnap")?
        || !optional(base, "actor")?.eq(player)?
        || !optional(base, "then")?.eq("discard")?
        || !optional(base, "zone")?.eq("hand")?
        || !true_value(&optional(base, "hidden")?)?
        || !optional(base, "players")?.eq(PyList::new(py, [&target])?)?
        || !reference(&target, "$target.0", bound)?
        || !optional(base, "count")?.eq(2)?
        || !optional(upgraded, "count")?.eq(4)?
        || !quantity_only(base, upgraded, "count")?
    {
        return Err(fail(
            "Main-phase discard must keep its original private affected player and exact quantities",
        ));
    }
    host.get("_PLAYER_TARGET")
}

fn main_scaled_target<'py>(
    host: &Host<'_, 'py>,
    usual: &Object<'py>,
    result: &Object<'py>,
    bound: bool,
) -> PyResult<Object<'py>> {
    let op = optional(usual, "op")?;
    if op.eq("damage")? || op.eq("damage_fixed_set")? {
        return main_damage(host, usual, result, bound);
    }
    let card = optional(usual, "card")?;
    let first = optional(usual, "power")?;
    let upgraded = optional(result, "power")?;
    let py = host.py();
    let expected = wire!(py,"op"=>"modify_stats_until_end_of_turn","card"=>&card,"power"=>&first,"toughness"=>&first);
    let next = wire!(py,"op"=>"modify_stats_until_end_of_turn","card"=>&card,"power"=>&upgraded,"toughness"=>&upgraded);
    if !reference(&card, "$target.0", bound)?
        || !usual.eq(expected)?
        || !result.eq(next)?
        || !exact_int(&first)
        || !exact_int(&upgraded)
        || !first.ge(1)?
        || !first.lt(&upgraded)?
        || !upgraded.le(20)?
    {
        return Err(fail(
            "Main-phase pump requires two literal equal power/toughness bonuses to the same creature",
        ));
    }
    creature_target(host)
}

#[pyfunction]
fn origin_artifact_enchantment_schema(py: Python<'_>) -> PyResult<Namespace<'_>> {
    Ok(
        wire!(py,"zones"=>PyList::new(py,["battlefield"])? ,"categories"=>PyList::new(py,["permanent"])? ,
             "types_any"=>PyList::new(py,["artifact","enchantment"])? ,"count"=>1),
    )
}

#[pyfunction]
fn origin_optional_exile_schema(py: Python<'_>) -> PyResult<Namespace<'_>> {
    let first = origin_artifact_enchantment_schema(py)?;
    let second = origin_artifact_enchantment_schema(py)?;
    for group in [&first, &second] {
        group.del_item("count")?;
        group.set_item("max", 1)?;
    }
    first.set_item("id", "target_0")?;
    first.set_item("min", 1)?;
    second.set_item("id", "target_1")?;
    second.set_item("min", 0)?;
    second.set_item("different_from_groups", PyList::new(py, ["target_0"])?)?;
    Ok(wire!(py,"groups"=>PyList::new(py,[first,second])?))
}

#[pyfunction]
fn origin_exile_instruction<'py>(card: &Object<'py>) -> PyResult<Namespace<'py>> {
    Ok(wire!(card.py(),"op"=>"exile_permanent", "card"=>card))
}

#[pyfunction]
fn origin_optional_exile_instruction<'py>(
    card: &Object<'py>,
    player: &Object<'py>,
) -> PyResult<Namespace<'py>> {
    let py = card.py();
    Ok(
        wire!(py,"op"=>"offer_optional_effect","player"=>player,"effects"=>PyList::new(py,[origin_exile_instruction(card)?])?),
    )
}

fn main_exile_targets<'py>(
    usual: &[Object<'py>],
    alternate: &[Object<'py>],
    player: &Object<'py>,
    bound: bool,
    primary: &Object<'py>,
    bonus: &Object<'py>,
) -> PyResult<Namespace<'py>> {
    if usual.len() != 1 || alternate.len() != 2 {
        return Err(fail(
            "The main-phase exile requires exactly its original two target roles",
        ));
    }
    let first = &usual[0];
    let optional = &alternate[1];
    let children = optional.call_method1("get", ("effects",))?;
    if !first.eq(&alternate[0])?
        || !children.is_instance_of::<PyList>()
        || children.len()? != 1
        || !mapping(&children.get_item(0)?)?
        || !first.contains("card")?
        || !children.get_item(0)?.contains("card")?
    {
        return Err(fail(
            "The optional second exile must retain its original independent first exile",
        ));
    }
    let first_ref = first.get_item("card")?;
    let second_ref = children.get_item(0)?.get_item("card")?;
    if !first.eq(origin_exile_instruction(&first_ref)?)?
        || !optional.eq(origin_optional_exile_instruction(&second_ref, player)?)?
    {
        return Err(fail(
            "The conditional second target requires its exact optional exile",
        ));
    }
    if !bound && (!first_ref.eq(primary)? || !second_ref.eq(bonus)?) {
        return Err(fail(
            "The conditional exile must retain both originally announced target roles",
        ));
    }
    if bound
        && ((!first_ref.is_none() && !reference(&first_ref, "", true)?)
            || (!second_ref.is_none() && !reference(&second_ref, "", true)?)
            || (!first_ref.is_none() && first_ref.eq(second_ref)?))
    {
        return Err(fail(
            "Both resolved exile targets must retain distinct public object references",
        ));
    }
    origin_optional_exile_schema(first.py())
}

#[pyfunction]
fn validate_origin_main_exile<'py>(
    usual: &Object<'py>,
    alternate: &Object<'py>,
    player: &Object<'py>,
    bound: bool,
    primary: &Object<'py>,
    bonus: &Object<'py>,
) -> PyResult<Namespace<'py>> {
    main_exile_targets(
        &collect(usual)?,
        &collect(alternate)?,
        player,
        bound,
        primary,
        bonus,
    )
}

#[pyfunction]
fn available_origin_main_exile<'py>(alternate: &Object<'py>) -> PyResult<Bound<'py, PyTuple>> {
    if alternate
        .get_item(1)?
        .get_item("effects")?
        .get_item(0)?
        .get_item("card")?
        .is_none()
    {
        PyTuple::new(alternate.py(), [alternate.get_item(0)?])
    } else {
        PyTuple::new(alternate.py(), collect(alternate)?)
    }
}

#[pyfunction]
fn validate_main_phase_wire<'py>(
    effect: &Object<'py>,
    bound: bool,
    namespace: &Namespace<'py>,
) -> PyResult<(Object<'py>, Bound<'py, PyTuple>, Object<'py>)> {
    let host = Host(namespace);
    let py = host.py();
    if !base_wrapper(effect)? || !kind_is(effect, &host.get("MAIN_PHASE_CAST_VERSIONS")?)? {
        return Err(fail(
            "Main-phase replacement requires its exact instruction and complete branches",
        ));
    }
    let condition = host.get("MainPhaseCastCondition")?.call0()?;
    let player = effect.get_item("player")?;
    let fact = effect.get_item("cast_fact")?;
    if !match_condition(effect, &condition)?
        || !reference(&player, "$controller", bound)?
        || (if bound {
            !exact_bool(&fact)
        } else {
            !fact.eq(host.get("MAIN_PHASE_CAST_REFERENCE")?)?
        })
    {
        return Err(fail(
            "Main-phase replacement requires its original controller and actual cast fact",
        ));
    }
    let version = effect.get_item("schema_version")?;
    let additive = use_version(&host, &version, "MAIN_PHASE_CAST_ADDITIVE_VERSION")?;
    let preparation = use_version(&host, &version, "MAIN_PHASE_CAST_PREPARATION_VERSION")?;
    let untap = use_version(&host, &version, "MAIN_PHASE_CAST_UNTAP_VERSION")?;
    let discard = use_version(&host, &version, "MAIN_PHASE_CAST_DISCARD_VERSION")?;
    let exile = use_version(&host, &version, "MAIN_PHASE_OPTIONAL_EXILE_VERSION")?;
    let bonus = if untap {
        2
    } else if additive || preparation || exile {
        1
    } else {
        0
    };
    let ids = effect.get_item("mechanic_ids")?;
    let base_ids = effect.get_item("otherwise_mechanic_ids")?;
    if !mechanic_names(&ids)? || !mechanic_names(&base_ids)? {
        return Err(fail("Main-phase results require their fixed result owners"));
    }
    if bonus > 0 {
        let ids = py.get_type::<pyo3::types::PySet>().call1((ids,))?;
        for id in base_ids.try_iter()? {
            if !ids.contains(id?)? {
                return Err(fail(
                    "Main-phase branches must preserve their original result owners",
                ));
            }
        }
    } else if !base_ids.eq(ids)? {
        return Err(fail(
            "Main-phase branches must preserve their original result owners",
        ));
    }
    let invalid = || fail("Main-phase replacement requires both complete results");
    let Some(normal) = branch(effect, "otherwise_effects")? else {
        return Err(invalid());
    };
    let Some(alternate) = branch(effect, "effects")? else {
        return Err(invalid());
    };
    if !(1..=2).contains(&normal.len()) || alternate.len() != normal.len() + bonus {
        return Err(invalid());
    }
    let usual = normal
        .iter()
        .map(|child| clean(&host, child))
        .collect::<PyResult<Vec<_>>>()?;
    let changed = alternate
        .iter()
        .map(|child| clean(&host, child))
        .collect::<PyResult<Vec<_>>>()?;
    let target = if additive {
        main_addendum(&host, &usual, &changed, &player, bound)?
    } else if preparation {
        main_prepare(&host, &usual, &changed, &player, bound)?
    } else if untap {
        main_untap(&host, &usual, &changed, &player, bound)?
    } else if discard {
        main_discard_target(&host, &usual, &changed, &player, bound)?
    } else if exile {
        let target = main_exile_targets(
            &usual,
            &changed,
            &player,
            bound,
            &host.get("PRIMARY_EXILE_REF")?,
            &host.get("BONUS_EXILE_REF")?,
        )?
        .into_any();
        if bound {
            return Ok((
                condition,
                available_origin_main_exile(&PyTuple::new(py, changed)?.into_any())?,
                target,
            ));
        }
        target
    } else if usual.len() == 2 {
        main_draw_discard(&host, &usual, &changed, bound)?
    } else {
        main_scaled_target(&host, &usual[0], &changed[0], bound)?
    };
    Ok((condition, PyTuple::new(py, alternate)?, target))
}

#[pyfunction]
fn native_next_instant_or_sorcery_copy_text(text: &str) -> bool {
    text.eq_ignore_ascii_case(concat!(
        "When you cast your next instant or sorcery spell this turn, copy that spell. ",
        "You may choose new targets for the copy."
    ))
}

#[pyfunction]
fn is_casting_player_mandatory_discard_text(text: &str) -> bool {
    text.eq_ignore_ascii_case("Whenever a player casts a spell, that player discards a card.")
}

#[pyfunction]
fn native_off_turn_opponent_elephant_text(text: &str) -> bool {
    text.split_whitespace()
        .collect::<Vec<_>>()
        .join(" ")
        .replace('’', "'")
        .eq_ignore_ascii_case(concat!(
            "Whenever an opponent casts a spell, if it's not their turn, ",
            "you create a 3/3 green Elephant creature token."
        ))
}

#[pyfunction]
fn is_off_turn_cast_controller_damage_text(text: &str) -> bool {
    text.replace('’', "'").eq_ignore_ascii_case(concat!(
        "Whenever a player casts a spell, if it's not their turn, ",
        "this creature deals 4 damage to them."
    ))
}

#[pyfunction]
fn native_cast_value_five_reduction_and_protection(text: &str) -> bool {
    text.replace('’', "'").eq_ignore_ascii_case(concat!(
        "Spells you cast with mana value 5 or greater cost {1} less to cast ",
        "and can't be countered."
    ))
}

#[pyfunction]
fn native_first_creature_timing_cost_text(text: &str) -> bool {
    text.eq_ignore_ascii_case(concat!(
        "The first creature spell you cast each turn costs {2} less to cast ",
        "and can be cast as though it had flash.",
    ))
}

#[pyfunction]
fn native_controller_noncreature_or_dragon_cast_body(text: &str) -> Option<String> {
    let (head, body) = text.split_once(", ")?;
    ((head.eq_ignore_ascii_case("Whenever you cast a noncreature or Dragon spell")
        || head.eq_ignore_ascii_case("Whenever you cast a noncreature spell or a Dragon spell"))
        && !body.is_empty())
    .then(|| body.to_owned())
}

#[pyfunction]
fn native_first_creature_cast_available(
    events: &Bound<'_, PyAny>,
    controller: &str,
) -> PyResult<bool> {
    for event in events.try_iter()? {
        let event = event?;
        if event.getattr("kind")?.eq("spell_cast")?
            && event.getattr("actor")?.eq(controller)?
            && event.getattr("types")?.contains("creature")?
        {
            return Ok(false);
        }
    }
    Ok(true)
}

#[pyfunction]
fn is_spell_mastery_fixed_mana_text(text: &str) -> bool {
    text.trim().eq_ignore_ascii_case(concat!(
        "If there are two or more instant and/or sorcery cards in your graveyard, ",
        "add {B}{B}{B}."
    ))
}

pub(crate) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(is_spell_mastery_fixed_mana_text, module)?)?;
    module.add_function(wrap_pyfunction!(
        native_first_creature_timing_cost_text,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        native_first_creature_cast_available,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        native_cast_value_five_reduction_and_protection,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        is_off_turn_cast_controller_damage_text,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        native_off_turn_opponent_elephant_text,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        is_casting_player_mandatory_discard_text,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        native_next_instant_or_sorcery_copy_text,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(cast_origin_spell_template, module)?)?;
    module.add_function(wrap_pyfunction!(main_phase_spell_template, module)?)?;
    module.add_function(wrap_pyfunction!(cast_origin_compiler_call, module)?)?;
    module.add_function(wrap_pyfunction!(validate_origin_cast_wire, module)?)?;
    module.add_function(wrap_pyfunction!(validate_main_phase_wire, module)?)?;
    module.add_function(wrap_pyfunction!(is_main_phase_cast_wire, module)?)?;
    module.add_function(wrap_pyfunction!(needs_main_phase_cast_wire, module)?)?;
    module.add_function(wrap_pyfunction!(actual_origin_cast, module)?)?;
    module.add_function(wrap_pyfunction!(actual_main_phase_cast, module)?)?;
    module.add_function(wrap_pyfunction!(
        native_controller_noncreature_or_dragon_cast_body,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(cast_fact_validate, module)?)?;
    module.add_function(wrap_pyfunction!(cast_fact_from_event, module)?)?;
    module.add_function(wrap_pyfunction!(cast_fact_from_wire, module)?)?;
    module.add_function(wrap_pyfunction!(cast_fact_wire, module)?)?;
    module.add_function(wrap_pyfunction!(origin_condition_wire, module)?)?;
    module.add_function(wrap_pyfunction!(main_phase_condition_wire, module)?)?;
    module.add_function(wrap_pyfunction!(
        native_sacrifice_with_mana_flashback_price,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        origin_artifact_enchantment_schema,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(origin_optional_exile_schema, module)?)?;
    module.add_function(wrap_pyfunction!(origin_exile_instruction, module)?)?;
    module.add_function(wrap_pyfunction!(origin_optional_exile_instruction, module)?)?;
    module.add_function(wrap_pyfunction!(validate_origin_main_exile, module)?)?;
    module.add_function(wrap_pyfunction!(available_origin_main_exile, module)?)?;
    Ok(())
}
