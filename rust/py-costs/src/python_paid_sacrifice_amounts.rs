//! Paid-sacrifice scalar lowering through the existing price and result owners.

use pyo3::prelude::*;
use pyo3::types::{PyString, PyTuple};

use np_python_bridge::python_recursion::RecursiveCall;
use np_python_bridge::python_scalar_bridge::{
    Optional, Value, attr, call, dict_copy, fields, get, map, optional, project_children, string,
    tuple,
};

const MODEL: &str = "quorune.scalar_effect_amount_model";
const CAST_X: &str = "quorune.query_effect_amount_model";
const DECLARED: &str = "quorune.compiler.declared_effect_amounts";
const SCALAR: &str = "scalar-effect-amount";
const PAID_STAT: &str = "paid-sacrifice-creature-stat";
const PAID_MANA: &str = "paid-sacrifice-mana-value";
const STAT_PHRASE: &str = r"the sacrificed creature['’]s (?P<field>power|toughness)";
const MANA_PHRASE: &str =
    r"the sacrificed (?P<permanent_type>artifact|creature|permanent)['’]s mana value";

struct PaidGrammar<'py> {
    py: Python<'py>,
    regex: Bound<'py, PyModule>,
    ignore: Value<'py>,
}

impl<'py> PaidGrammar<'py> {
    fn new(py: Python<'py>) -> PyResult<Self> {
        let regex = py.import("quorune.compiler.regex_working_set")?;
        let ignore = regex.getattr("I")?;
        Ok(Self { py, regex, ignore })
    }

    fn full(&self, pattern: &str, text: &str) -> Optional<'py> {
        Ok(optional(self.regex.call_method1(
            "fullmatch",
            (pattern, text, &self.ignore),
        )?))
    }

    fn mana_output(&self, text: &str) -> Optional<'py> {
        self.full(
            &format!(r"Add an amount of (?P<symbol>\{{[WUBRGC]\}}) equal to {MANA_PHRASE}\."),
            text,
        )
    }

    fn stat_body(&self, text: &str) -> PyResult<Option<(String, String)>> {
        if let Some(definition) = self.full(
            &format!(r"(?P<body>.+?), where X is (?:equal to )?{STAT_PHRASE}\."),
            text,
        )? {
            let body: String = definition.get_item("body")?.extract()?;
            return Ok(Some((body + ".", folded(&definition.get_item("field")?)?)));
        }
        if !self
            .regex
            .call_method1("search", (r"\bX\b", text))?
            .is_none()
        {
            return Ok(None);
        }
        let rewrites = [
            (
                format!(r"(?P<verb>deals?) damage equal to {STAT_PHRASE} to "),
                r"\g<verb> X damage to ",
            ),
            (
                format!(
                    r"(?P<verb>deals?) damage to (?P<target>[^.]+?) equal to {STAT_PHRASE}(?=\.)"
                ),
                r"\g<verb> X damage to \g<target>",
            ),
            (
                format!(r"(?P<verb>draws?) cards equal to {STAT_PHRASE}"),
                r"\g<verb> X cards",
            ),
            (
                format!(r"(?P<verb>mills?) cards equal to {STAT_PHRASE}"),
                r"\g<verb> X cards",
            ),
            (
                format!(
                    r"Put a number of (?P<counter>\+1/\+1) counters on (?P<target>[^.]+?) equal to {STAT_PHRASE}"
                ),
                r"Put X \g<counter> counters on \g<target>",
            ),
            (
                format!(r"(?P<verb>gains?) life equal to {STAT_PHRASE}"),
                r"\g<verb> X life",
            ),
            (
                format!(r"(?P<result>Each opponent loses) life equal to {STAT_PHRASE}"),
                r"\g<result> X life",
            ),
        ];
        let mut output = text.to_owned();
        let mut fields = std::collections::BTreeSet::new();
        for (pattern, replacement) in rewrites {
            for matched in self
                .regex
                .call_method1("finditer", (&pattern, &output, &self.ignore))?
                .try_iter()?
            {
                fields.insert(folded(&matched?.get_item("field")?)?);
            }
            output = self
                .regex
                .call_method1("sub", (pattern, replacement, &output, 0, &self.ignore))?
                .extract()?;
        }
        Ok((fields.len() == 1).then(|| (output, fields.into_iter().next().unwrap_or_default())))
    }
}

fn folded(value: &Value<'_>) -> PyResult<String> {
    value.call_method0("casefold")?.extract()
}

fn history_wire<'py>(
    py: Python<'py>,
    origin: &str,
    field: &str,
    coefficient: Value<'py>,
    version: u8,
) -> PyResult<Value<'py>> {
    let origin = attr(py, MODEL, "ScalarAmountOrigin")?.getattr(origin)?;
    let kwargs = fields!(py, "characteristic" => field, "coefficient" => coefficient, "schema_version" => version);
    call(
        py,
        MODEL,
        "ScalarEffectAmountSpec",
        (origin,),
        Some(&kwargs),
    )?
    .call_method0("to_dict")
}

fn stat_wire<'py>(py: Python<'py>, field: &str, coefficient: Value<'py>) -> PyResult<Value<'py>> {
    history_wire(py, "PAID_SACRIFICE_CREATURE", field, coefficient, 9)
}

fn mana_wire(py: Python<'_>) -> PyResult<Value<'_>> {
    history_wire(
        py,
        "PAID_SACRIFICE_MANA_VALUE",
        "mana_value",
        1i32.into_pyobject(py)?.into_any(),
        12,
    )
}

fn cast_projection<'py>(root: &Value<'py>, stat: Option<&str>) -> PyResult<Value<'py>> {
    let py = root.py();
    let _guard = RecursiveCall::enter(py, c" while projecting a paid sacrifice amount")?;
    let mapping = map(root)?;
    if mapping && get(root, "kind")?.eq(attr(py, CAST_X, "CAST_X_AMOUNT_KIND")?)? {
        let coefficient = attr(py, CAST_X, "CastXAmountSpec")?
            .call_method1("from_dict", (root,))?
            .getattr("coefficient")?;
        return if let Some(field) = stat {
            stat_wire(py, field, coefficient)
        } else {
            history_wire(
                py,
                "PAID_SACRIFICE_MANA_VALUE",
                "mana_value",
                coefficient,
                12,
            )
        };
    }
    if !mapping && !np_python_bridge::python_scalar_bridge::sequence(root) {
        return Ok(root.clone());
    }
    project_children(root, mapping, |child, _| cast_projection(child, stat))
}

fn amount_slot<'py>(effect: &Value<'py>, field: &str, amount: Value<'py>) -> PyResult<Value<'py>> {
    let current = dict_copy(effect)?;
    current.set_item(field, amount)?;
    Ok(current.into_any())
}

fn finish_paid<'py>(compiled: &Value<'py>, effects: &[Value<'py>], marker: &str) -> Optional<'py> {
    let py = compiled.py();
    let name: String = compiled.get_item(0)?.extract()?;
    let marker_to_remove = attr(py, DECLARED, "DECLARED_EFFECT_AMOUNT_MECHANIC")?;
    let mut dependencies = Vec::new();
    for mechanic in compiled.get_item(3)?.try_iter()? {
        let mechanic = mechanic?;
        if !mechanic.eq(&marker_to_remove)? {
            dependencies.push(mechanic)
        }
    }
    dependencies.extend([string(py, SCALAR), string(py, marker)]);
    Ok(Some(tuple(
        py,
        &[
            string(py, &format!("paid-sacrifice-{name}")),
            tuple(py, effects)?,
            compiled.get_item(2)?,
            tuple(py, &dependencies)?,
        ],
    )?))
}

fn declared<'py>(
    py: Python<'py>,
    body: &str,
    source_name: &str,
    fixed: &Value<'py>,
) -> Optional<'py> {
    let kwargs = fields!(py, "source_name" => source_name, "compile_fixed" => fixed, "cast_x_available" => true);
    let compiled = call(
        py,
        DECLARED,
        "declared_effect_amount_template",
        (body,),
        Some(&kwargs),
    )?;
    if compiled.is_none()
        || compiled.get_item(3)?.contains(attr(
            py,
            "quorune.compiler.announced_target_sets",
            "ANNOUNCED_TARGET_SET_MECHANIC",
        )?)?
    {
        return Ok(None);
    }
    Ok(Some(compiled))
}

fn paid_stats<'py>(
    grammar: &PaidGrammar<'py>,
    source: &str,
    source_name: &str,
    fixed: &Value<'py>,
) -> Optional<'py> {
    let py = grammar.py;
    let draw_life = grammar.full(concat!(r"You draw cards equal to the sacrificed creature['’]s power, then you gain life equal to ",
        r"(?:its|the sacrificed creature['’]s) toughness\."), source)?.is_some();
    let draw_discard = grammar
        .full(
            concat!(
                r"(?:You )?draw cards equal to the sacrificed creature['’]s toughness, ",
                r"then (?:you )?discard cards equal to (?:its|the sacrificed creature['’]s) power\."
            ),
            source,
        )?
        .is_some();
    if draw_life || draw_discard {
        let (body, tail, field, draw_stat, next_stat) = if draw_life {
            (
                "You draw 2 cards, then you gain 3 life.",
                "life",
                "delta",
                "power",
                "toughness",
            )
        } else {
            (
                "Draw 2 cards, then discard 3 cards.",
                "choose_cards_apnap",
                "count",
                "toughness",
                "power",
            )
        };
        let compiled = fixed.call1((body,))?;
        let effects = compiled.get_item(1)?;
        if compiled.get_item(0)?.is_none()
            || !compiled.get_item(2)?.is_none()
            || effects.len()? != 2
        {
            return Ok(None);
        }
        let draw = effects.get_item(0)?;
        let second = effects.get_item(1)?;
        if !get(&draw, "op")?.eq("draw")?
            || !get(&draw, "count")?.eq(2)?
            || !get(&second, "op")?.eq(tail)?
            || !get(&second, field)?.eq(3)?
        {
            return Ok(None);
        }
        let effects = [
            amount_slot(
                &draw,
                "count",
                stat_wire(py, draw_stat, 1i32.into_pyobject(py)?.into_any())?,
            )?,
            amount_slot(
                &second,
                field,
                stat_wire(py, next_stat, 1i32.into_pyobject(py)?.into_any())?,
            )?,
        ];
        return finish_paid(&compiled, &effects, PAID_STAT);
    }
    let Some((body, field)) = grammar.stat_body(source)? else {
        return Ok(None);
    };
    let Some(compiled) = declared(py, &body, source_name, fixed)? else {
        return Ok(None);
    };
    let effects = project_effects(&compiled, Some(&field))?;
    if scalar_count(py, &effects)? == 0 {
        return Ok(None);
    }
    finish_paid(&compiled, &effects, PAID_STAT)
}

fn project_effects<'py>(compiled: &Value<'py>, stat: Option<&str>) -> PyResult<Vec<Value<'py>>> {
    compiled
        .get_item(1)?
        .try_iter()?
        .map(|effect| cast_projection(&effect?, stat))
        .collect()
}

fn scalar_count<'py>(py: Python<'py>, effects: &[Value<'py>]) -> PyResult<usize> {
    call(
        py,
        MODEL,
        "scalar_amount_specs",
        (tuple(py, effects)?,),
        None,
    )?
    .len()
}

fn matches_price(matched: &Value<'_>, price: &Value<'_>) -> PyResult<bool> {
    let subject = folded(&matched.get_item("permanent_type")?)?;
    Ok(subject == "permanent"
        || price
            .getattr("predicate")?
            .getattr("types_any")?
            .eq(PyTuple::new(price.py(), [subject])?)?)
}

fn paid_mana_amount<'py>(
    grammar: &PaidGrammar<'py>,
    source: &str,
    source_name: &str,
    fixed: &Value<'py>,
    price: &Value<'py>,
) -> Optional<'py> {
    let py = grammar.py;
    if let Some(matched) = grammar.full(
        &format!(
            r"Add X mana in any combination of (?:\{{B\}} (?:and/or|and) \{{R\}}|\{{R\}} (?:and/or|and) \{{B\}}), where X is (?:equal to )?{MANA_PHRASE}\."
        ),
        source,
    )? {
        if !matches_price(&matched, price)?
            || folded(&matched.get_item("permanent_type")?)? != "creature"
        {
            return Ok(None);
        }
        let choice = call(
            py,
            "quorune.variable_resolution_mana_model",
            "VariableResolutionManaChoiceSpec",
            ("combination", ("B", "R"), mana_wire(py)?),
            None,
        )?
        .call_method0("effect")?;
        return Ok(Some(tuple(
            py,
            &[
                string(py, "paid-sacrifice-variable-resolution-mana-v3"),
                tuple(py, &[choice])?,
                py.None().into_bound(py),
                tuple(
                    py,
                    &[
                        string(py, "fixed-resolution-mana"),
                        string(py, "variable-resolution-mana-choice"),
                        string(py, SCALAR),
                        string(py, PAID_MANA),
                    ],
                )?,
            ],
        )?));
    }
    if let Some(matched) = grammar.mana_output(source)? {
        if !matches_price(&matched, price)? {
            return Ok(None);
        }
        let color: String = matched
            .get_item("symbol")?
            .call_method0("upper")?
            .extract()?;
        let compiled = call(
            py,
            "quorune.compiler.fixed_resolution_mana",
            "fixed_resolution_mana_effect_template",
            (format!("Add {color}."),),
            None,
        )?;
        let result = amount_slot(
            &compiled.get_item(1)?.get_item(0)?,
            "amount",
            mana_wire(py)?,
        )?;
        return finish_paid(&compiled, &[result], PAID_MANA);
    }
    let paid = r"the sacrificed (?P<permanent_type>artifact|creature|permanent)";
    let rewrites = [
        (
            format!(r"Draw cards equal to {MANA_PHRASE}\."),
            "Draw X cards.",
        ),
        (
            format!(r"Draw cards equal to the mana value of {paid}\."),
            "Draw X cards.",
        ),
        (
            format!(r"You gain life equal to {MANA_PHRASE}\.(?P<tail> Draw [^.]+\.)?"),
            r"You gain X life.\g<tail>",
        ),
        (
            format!(
                r"(?P<body>Put X \+1/\+1 counters on target creature), where X is {MANA_PHRASE}\."
            ),
            r"\g<body>.",
        ),
    ];
    for (pattern, replacement) in rewrites {
        if let Some(matched) = grammar.full(&pattern, source)? {
            if !matches_price(&matched, price)? {
                return Ok(None);
            }
            let normalized: String = matched.call_method1("expand", (replacement,))?.extract()?;
            let Some(compiled) = declared(py, &normalized, source_name, fixed)? else {
                return Ok(None);
            };
            let effects = project_effects(&compiled, None)?;
            if scalar_count(py, &effects)? != 1 {
                return Ok(None);
            }
            return finish_paid(&compiled, &effects, PAID_MANA);
        }
    }
    Ok(None)
}

#[pyclass]
struct PaidDamageCompiler {
    source_name: String,
    fixed: Py<PyAny>,
}

#[pymethods]
impl PaidDamageCompiler {
    fn __call__<'py>(&self, py: Python<'py>, text: &str) -> Optional<'py> {
        paid_stats(
            &PaidGrammar::new(py)?,
            text,
            &self.source_name,
            self.fixed.bind(py),
        )
    }
}

#[pyclass]
pub(crate) struct PaidSacrificeAmountCompiler;

#[pymethods]
impl PaidSacrificeAmountCompiler {
    #[staticmethod]
    fn has_paid_creature_mana_value_output(py: Python<'_>, text: &str) -> PyResult<bool> {
        let text: String = PyString::new(py, text).call_method0("strip")?.extract()?;
        let Some(matched) = PaidGrammar::new(py)?.mana_output(&text)? else {
            return Ok(false);
        };
        Ok(folded(&matched.get_item("permanent_type")?)? == "creature")
    }

    #[staticmethod]
    fn paid_sacrifice_activation_mana_output<'py>(ability: &Value<'py>) -> Optional<'py> {
        let py = ability.py();
        let text: String = ability
            .getattr("effect_text")?
            .call_method0("strip")?
            .extract()?;
        let Some(matched) = PaidGrammar::new(py)?.mana_output(&text)? else {
            return Ok(None);
        };
        let price = call(
            py,
            "quorune.public_quantity_mana_abilities",
            "paid_sacrifice_mana_price_type",
            (ability.getattr("choices")?,),
            None,
        )?;
        if !price.eq(folded(&matched.get_item("permanent_type")?)?)? {
            return Ok(None);
        }
        let symbol: String = matched.get_item("symbol")?.extract()?;
        let Some(color) = symbol.bytes().nth(1) else {
            return Ok(None);
        };
        let color = char::from(color.to_ascii_uppercase()).to_string();
        let amount = attr(py, MODEL, "ScalarEffectAmountSpec")?
            .call_method1("from_dict", (mana_wire(py)?,))?;
        let owner = "quorune.public_quantity_mana_model";
        let kwargs = fields!(py, "schema_version" => attr(py, owner, "PAID_SACRIFICE_QUANTITY_MANA_VERSION")?);
        Ok(Some(call(
            py,
            owner,
            "PublicQuantityManaOutput",
            ("fixed", (color,), amount),
            Some(&kwargs),
        )?))
    }

    #[staticmethod]
    fn is_activation_power_draw_text(text: &str) -> bool {
        text.trim()
            .replace('’', "'")
            .eq_ignore_ascii_case("Draw X cards, where X is that creature's power.")
    }

    #[staticmethod]
    fn paid_sacrifice_stat_template<'py>(
        py: Python<'py>,
        source: &str,
        source_name: &str,
        fixed: &Value<'py>,
    ) -> Optional<'py> {
        paid_stats(&PaidGrammar::new(py)?, source, source_name, fixed)
    }

    #[staticmethod]
    fn paid_sacrifice_amount_template<'py>(
        py: Python<'py>,
        text: &str,
        cost_schema: &Value<'py>,
        source_name: &str,
        fixed: &Value<'py>,
    ) -> Optional<'py> {
        let price = call(
            py,
            "quorune.rules.casting_additional_costs",
            "fixed_single_sacrifice_price",
            (cost_schema,),
            None,
        )?;
        if price.is_none() {
            return Ok(None);
        }
        let source: String = PyString::new(py, text).call_method0("strip")?.extract()?;
        let grammar = PaidGrammar::new(py)?;
        if let Some(value) = paid_mana_amount(&grammar, &source, source_name, fixed, &price)? {
            return Ok(Some(value));
        }
        if !price
            .getattr("predicate")?
            .getattr("types_any")?
            .eq(("creature",))?
        {
            return Ok(None);
        }
        let callback = Py::new(
            py,
            PaidDamageCompiler {
                source_name: source_name.into(),
                fixed: fixed.clone().unbind(),
            },
        )?;
        let kwargs = fields!(py, "compile_damage" => callback.bind(py));
        let linked = call(
            py,
            "quorune.compiler.damage_templates",
            "targeted_dealt_life_gain_template",
            (&source,),
            Some(&kwargs),
        )?;
        if linked.is_truthy()? {
            return Ok(Some(linked));
        }
        paid_stats(&grammar, &source, source_name, fixed)
    }
}
