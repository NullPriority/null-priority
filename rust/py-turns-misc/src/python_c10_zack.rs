//! Native paid-source capture and original Equipment inheritance.
use np_python_bridge::python_scalar_bridge::{attr, dict_copy, exact_fields, fields, get, map};
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use pyo3::types::{PyBool, PyDict, PyList, PyString, PyTuple};

const CAP: &str = "activation.sacrificed_source.counter_equipment_inheritance";
const MECHANIC: &str = "sacrificed-source-counter-equipment-inheritance";
const OP: &str = "sacrificed_source_counter_equipment_inheritance";
const CONTEXT: &str = "sacrificed_source_counter_equipment_v1";
const SELECT: &str = "choose_sacrificed_source_equipment";
const PLACE: &str = "place_sacrificed_source_counters";
const DEPS: [&str; 6] = [
    CAP,
    "activation.source_zone_change.fixed",
    "counter.producer.fixed_effect",
    "continuous.resolution.fixed_characteristics_until_end_of_turn",
    "attachment.action.targeted_equipment",
    "target.revalidate_resolution",
];

fn invalid(message: &str) -> PyErr {
    PyValueError::new_err(message.to_owned())
}
fn same(a: &Bound<'_, PyAny>, b: &Bound<'_, PyAny>) -> PyResult<bool> {
    let frozen = attr(a.py(), "quorune.replacement.immutable", "FrozenMap")?;
    frozen.call1((a,))?.eq(frozen.call1((b,))?)
}
fn rows<'py>(value: &Bound<'py, PyAny>) -> PyResult<Bound<'py, PyAny>> {
    let py = value.py();
    let tuple = py.import("builtins")?.getattr("tuple")?;
    let result = PyList::empty(py);
    for row in value.try_iter()? {
        result.append(tuple.call1((row?,))?)?;
    }
    tuple.call1((result,))
}
fn choice_error(py: Python<'_>, message: &str) -> PyErr {
    match attr(py, "quorune.semantic_choices.model", "SemanticChoiceError")
        .and_then(|cls| cls.call1((message,)))
    {
        Ok(value) => PyErr::from_value(value),
        Err(error) => error,
    }
}
fn eligible<'py>(
    effect: &Bound<'py, PyAny>,
    query: &Bound<'py, PyAny>,
) -> PyResult<Bound<'py, PyAny>> {
    let py = effect.py();
    let builtins = py.import("builtins")?;
    let candidates = builtins
        .getattr("set")?
        .call1((query.call_method0("choice_candidate_refs")?,))?;
    let identities = builtins
        .getattr("dict")?
        .call1((effect.get_item("equipment")?,))?;
    let sorted = builtins.getattr("sorted")?.call1((candidates,))?;
    let result = PyList::empty(py);
    for reference in sorted.try_iter()? {
        let reference = reference?;
        let row = query.getattr("object")?.call(
            (&reference,),
            Some(&fields!(py, "zones" => ("battlefield",))),
        )?;
        if !row.is_none()
            && !row.getattr("phased_out")?.is_truthy()?
            && identities
                .call_method1("get", (&reference,))?
                .eq(row.getattr("logical_object_id")?)?
        {
            result.append(reference)?;
        }
    }
    builtins.getattr("tuple")?.call1((result,))
}
fn frozen<'py>(value: &Bound<'py, PyAny>) -> PyResult<Bound<'py, PyAny>> {
    attr(value.py(), "quorune.replacement.immutable", "FrozenMap")?.call1((value,))
}
fn continue_with<'py>(
    effect: &Bound<'py, PyAny>,
    reason: &str,
    effects: &Bound<'py, PyAny>,
    intents: &Bound<'py, PyAny>,
) -> PyResult<Bound<'py, PyAny>> {
    let py = effect.py();
    let auto = attr(py, "quorune.semantic_choices.model", "AutoContinue")?
        .call((reason,), Some(&fields!(py, "prepend_effects" => effects)))?;
    attr(
        py,
        "quorune.semantic_choices.model",
        "SemanticChoicePreparation",
    )?
    .call(
        (py.None(), frozen(effect)?),
        Some(&fields!(py, "auto_continue" => auto, "preparation_intents" => intents)),
    )
}

#[pyclass(frozen)]
pub struct C10Zack;

#[pymethods]
impl C10Zack {
    #[staticmethod]
    fn graveyard_five_counter_batch_text(text: &str) -> bool {
        let normalized = text
            .split_whitespace()
            .collect::<Vec<_>>()
            .join(" ")
            .to_ascii_lowercase();
        normalized
            .strip_suffix(" activate only as a sorcery.")
            .unwrap_or(&normalized)
            == concat!(
                "choose target creature. put four +1/+1 counters, a flying counter, ",
                "a vigilance counter, a trample counter, and a lifelink counter on that creature."
            )
    }

    #[staticmethod]
    fn target_schema<'py>(py: Python<'py>) -> PyResult<Bound<'py, PyAny>> {
        attr(
            py,
            "quorune.compiler.direct_target",
            "direct_permanent_target_spec",
        )?
        .call1(("target creature you control",))?
        .call_method0("to_target_schema")
    }

    #[staticmethod]
    fn effect<'py>(py: Python<'py>) -> PyResult<Bound<'py, PyAny>> {
        Ok(
            fields!(py, "op" => OP, "schema_version" => 1, "card" => "$target.0",
            "source" => "$source", "facts" => format!("$context.{CONTEXT}"))
            .into_any(),
        )
    }

    #[staticmethod]
    fn valid_cost(value: &Bound<'_, PyAny>) -> PyResult<bool> {
        let py = value.py();
        if !map(value)?
            || !attr(py, "_np_rules_native", "native_nonzero_mana_profile")?
                .call1((get(value, "mana")?, (("GENERIC", 1),)))?
                .is_truthy()?
            || !get(value, "sacrifice_source")?.is(&PyBool::new(py, true))
            || !get(value, "tap_source")?.is(&PyBool::new(py, false))
        {
            return Ok(false);
        }
        let thawed = attr(py, "quorune.replacement.immutable", "thaw_value")?.call1((value,))?;
        let normalized = dict_copy(&thawed)?;
        normalized.set_item("text", "{T}")?;
        normalized.set_item("tap_source", true)?;
        normalized.set_item("sacrifice_source", false)?;
        normalized.set_item(
            "mana",
            fields!(py, "B" => 0, "C" => 0, "G" => 0, "GENERIC" => 0,
            "R" => 0, "U" => 0, "W" => 0),
        )?;
        attr(
            py,
            "quorune.compiler.activated_costs",
            "plain_tap_activation_price_is_closed",
        )?
        .call1((normalized,))?
        .is_truthy()
    }

    #[staticmethod]
    fn template<'py>(
        ability: &Bound<'py, PyAny>,
        text: &Bound<'py, PyAny>,
        source_name: &Bound<'py, PyAny>,
        public_timing: &Bound<'py, PyAny>,
    ) -> PyResult<Bound<'py, PyAny>> {
        let py = ability.py();
        let normalized =
            PyString::new(py, " ").call_method1("join", (text.call_method0("split")?,))?;
        let subject = attr(
            py,
            "_np_rules_native",
            "native_sacrificed_equipment_result_source",
        )?
        .call1((normalized,))?;
        if subject.is_none() {
            return Ok(py.None().into_bound(py));
        }
        let reference = attr(py, "quorune.rules.source_references", "SourceReferenceSpec")?
            .call1((source_name,))?;
        if !reference.call_method1("matches", (subject,))?.is_truthy()?
            || !ability
                .getattr("zones")?
                .eq(PyTuple::new(py, ["battlefield"])?)?
            || ability.getattr("mana_ability")?.is_truthy()?
            || ability.getattr("sorcery_speed")?.is_truthy()?
        {
            return Ok(py.None().into_bound(py));
        }
        let cost = attr(
            py,
            "quorune.compiler.activated_costs",
            "activated_ability_cost",
        )?
        .call(
            (ability,),
            Some(&fields!(py, "public_timing" => public_timing)),
        )?;
        if !Self::valid_cost(&cost)? {
            return Ok(py.None().into_bound(py));
        }
        Ok(PyTuple::new(
            py,
            [
                PyString::new(py, "sacrificed-source-counter-equipment-inheritance-v1").into_any(),
                PyTuple::new(py, [Self::effect(py)?])?.into_any(),
                Self::target_schema(py)?,
                PyTuple::new(py, [MECHANIC, "cr-115-targets"])?.into_any(),
            ],
        )?
        .into_any())
    }

    #[staticmethod]
    fn node_capabilities<'py>(
        effects: &Bound<'py, PyAny>,
        target: &Bound<'py, PyAny>,
        mechanics: &Bound<'py, PyAny>,
        zone: &Bound<'py, PyAny>,
        cost: &Bound<'py, PyAny>,
    ) -> PyResult<Bound<'py, PyAny>> {
        let py = effects.py();
        let target = if target.is_truthy()? {
            target.clone()
        } else {
            PyDict::new(py).into_any()
        };
        if zone.eq("battlefield")?
            && mechanics.contains(MECHANIC)?
            && Self::valid_cost(cost)?
            && same(&target, &Self::target_schema(py)?)?
            && effects.len()? == 1
            && same(&effects.get_item(0)?, &Self::effect(py)?)?
        {
            return Ok(PyTuple::new(py, DEPS)?.into_any());
        }
        Ok(PyTuple::empty(py).into_any())
    }

    #[staticmethod]
    fn runtime<'py>(program: &Bound<'py, PyAny>) -> PyResult<Bound<'py, PyAny>> {
        let py = program.py();
        let effects = program.getattr("effects")?;
        let mut marked = program.getattr("capability_dependencies")?.contains(CAP)?;
        if !marked {
            for effect in effects.try_iter()? {
                if get(&effect?, "op")?.eq(OP)? {
                    marked = true;
                    break;
                }
            }
        }
        if !marked {
            return Ok(PyTuple::empty(py).into_any());
        }
        let required = Self::node_capabilities(
            &effects,
            &program.getattr("target_schema")?,
            &program.getattr("coverage")?,
            &program.getattr("active_zone")?,
            &program.getattr("cost_schema")?,
        )?;
        let handlers = program.getattr("handlers")?;
        if !required.is_truthy()?
            || !program.getattr("event")?.eq("activate")?
            || !program.getattr("event_condition")?.is_none()
            || !program.getattr("trigger_limit")?.is_none()
            || handlers.len()? != 1
            || program
                .getattr("provenance")?
                .call_method1("get", ("granted_only",))?
                .is_truthy()?
        {
            return Err(invalid(
                "Counter and Equipment inheritance requires its exact self-sacrifice activation",
            ));
        }
        let ability = attr(
            py,
            "quorune.semantic_runtime.activated_abilities",
            "ActivatedAbilityCatalogHandler",
        )?
        .call0()?
        .call_method1("validate", (handlers.get_item(0)?,))?;
        let cost = attr(
            py,
            "quorune.compiler.activated_costs",
            "activated_ability_cost",
        )?
        .call1((&ability,))?;
        if !ability
            .getattr("builtin_semantic_key")?
            .eq(program.getattr("key")?)?
            || !same(&cost, &program.getattr("cost_schema")?)?
            || ability.getattr("mana_ability")?.is_truthy()?
            || ability.getattr("sorcery_speed")?.is_truthy()?
        {
            return Err(invalid("The original sacrifice catalog no longer matches"));
        }
        Ok(required)
    }

    #[staticmethod]
    fn capture<'py>(
        host: &Bound<'py, PyAny>,
        program: &Bound<'py, PyAny>,
        source: &Bound<'py, PyAny>,
    ) -> PyResult<Bound<'py, PyAny>> {
        let py = host.py();
        if program.is_none() {
            return Ok(PyDict::new(py).into_any());
        }
        let mut marked = false;
        for effect in program.getattr("effects")?.try_iter()? {
            if get(&effect?, "op")?.eq(OP)? {
                marked = true;
                break;
            }
        }
        if !marked {
            return Ok(PyDict::new(py).into_any());
        }
        let required = Self::runtime(program)?;
        if !host
            .call_method1("semantic_program_is_current_trusted", (program,))?
            .is_truthy()?
            || !required.is_truthy()?
        {
            return Err(invalid(
                "Sacrificed-source facts require a trusted closed program",
            ));
        }
        for capability in DEPS {
            if !program
                .getattr("capability_dependencies")?
                .contains(capability)?
            {
                return Err(invalid(
                    "Sacrificed-source facts require a trusted closed program",
                ));
            }
        }
        let cards = host.getattr("state")?.getattr("cards")?;
        let rows = PyList::empty(py);
        for object_id in source.getattr("attachments")?.try_iter()? {
            let card = cards.call_method1("get", (object_id?,))?;
            if card.is_none()
                || !card.getattr("zone")?.eq("battlefield")?
                || !card
                    .getattr("attached_to")?
                    .eq(source.getattr("object_id")?)?
            {
                continue;
            }
            let data = host.call_method1("_effective_card_data", (&card,))?;
            let type_line = get(&data, "type_line")?;
            let line = if type_line.is_truthy()? {
                type_line.str()?.into_any()
            } else {
                PyString::new(py, "").into_any()
            };
            if host
                .call_method1("_type_parts", (line,))?
                .get_item(1)?
                .contains("equipment")?
            {
                rows.append(PyTuple::new(
                    py,
                    [card.getattr("ref")?, card.getattr("logical_object_id")?],
                )?)?;
            }
        }
        let counters = PyList::empty(py);
        for row in source
            .getattr("counters")?
            .call_method0("items")?
            .try_iter()?
        {
            let row = row?;
            if row.get_item(1)?.is_truthy()? {
                counters.append(row)?;
            }
        }
        let sorted = py.import("builtins")?.getattr("sorted")?;
        let counters = sorted.call1((counters,))?;
        let rows = sorted.call1((rows,))?;
        if !attr(
            py,
            "_np_rules_native",
            "native_sacrificed_source_facts_valid",
        )?
        .call1((&counters, &rows))?
        .is_truthy()?
        {
            return Err(invalid("Invalid original source facts"));
        }
        let result = PyDict::new(py);
        result.set_item(CONTEXT, fields!(py, "version" => 1, "source" => source.getattr("ref")?,
            "source_identity" => source.getattr("logical_object_id")?, "semantic_key" => program.getattr("key")?,
            "counters" => counters, "equipment" => rows))?;
        Ok(result.into_any())
    }

    #[staticmethod]
    fn bound_facts<'py>(
        item: &Bound<'py, PyAny>,
        program: &Bound<'py, PyAny>,
        value: &Bound<'py, PyAny>,
    ) -> PyResult<Bound<'py, PyAny>> {
        let py = item.py();
        if !map(value)?
            || !exact_fields(
                value,
                &[
                    "version",
                    "source",
                    "source_identity",
                    "semantic_key",
                    "counters",
                    "equipment",
                ],
            )?
            || !np_python_bridge::python_scalar_bridge::exact_int(&get(value, "version")?, 1)?
            || !(item.getattr("kind")?.eq("activated_ability")?
                || item.getattr("kind")?.eq("activated_ability_copy")?)
            || !item
                .getattr("semantic_key")?
                .eq(get(value, "semantic_key")?)?
            || !item
                .getattr("context")?
                .call_method1("get", ("source_logical_object_id",))?
                .eq(get(value, "source_identity")?)?
            || !Self::runtime(program)?.is_truthy()?
        {
            return Err(invalid(
                "Counter and Equipment facts lost their original paid source",
            ));
        }
        for capability in DEPS {
            if !program
                .getattr("capability_dependencies")?
                .contains(capability)?
            {
                return Err(invalid(
                    "Counter and Equipment facts lost their original paid source",
                ));
            }
        }
        let counters = rows(&get(value, "counters")?)?;
        let equipment = rows(&get(value, "equipment")?)?;
        if !attr(
            py,
            "_np_rules_native",
            "native_sacrificed_source_facts_valid",
        )?
        .call1((&counters, &equipment))?
        .is_truthy()?
        {
            return Err(invalid("Malformed paid source facts"));
        }
        Ok(PyTuple::new(py, [counters, equipment])?.into_any())
    }

    #[staticmethod]
    fn bind<'py>(
        host: &Bound<'py, PyAny>,
        item: &Bound<'py, PyAny>,
        raw: &Bound<'py, PyAny>,
    ) -> PyResult<Bound<'py, PyAny>> {
        let py = host.py();
        if !same(raw, &Self::effect(py)?)?
            || !item
                .getattr("context")?
                .call_method1("get", ("currently_resolving",))?
                .is(&PyBool::new(py, true))
        {
            return Err(invalid(
                "Inheritance requires its original resolving activation",
            ));
        }
        let key = item.getattr("semantic_key")?;
        let program = if key.is_truthy()? {
            host.getattr("semantics")?.call_method1("get", (&key,))?
        } else {
            py.None().into_bound(py)
        };
        let targets = item.getattr("targets")?;
        if program.is_none()
            || !host
                .call_method1("semantic_program_is_current_trusted", (&program,))?
                .is_truthy()?
            || targets.len()? != 1
        {
            return Err(invalid("Inheritance lost its trusted targeted activation"));
        }
        let context = item.getattr("context")?;
        let facts = Self::bound_facts(item, &program, &context.call_method1("get", (CONTEXT,))?)?;
        let target = targets.get_item(0)?;
        if target.is_none() {
            return Ok(py.None().into_bound(py));
        }
        let source = get(&context.get_item(CONTEXT)?, "source")?;
        Ok(
            fields!(py, "op" => OP, "schema_version" => 1, "player" => item.getattr("controller")?,
            "card" => target, "source" => source, "counters" => facts.get_item(0)?,
            "equipment" => facts.get_item(1)?, "stack" => item.getattr("ref")?)
            .into_any(),
        )
    }

    #[staticmethod]
    fn candidates<'py>(
        host: &Bound<'py, PyAny>,
        item: &Bound<'py, PyAny>,
        effect: &Bound<'py, PyAny>,
    ) -> PyResult<Bound<'py, PyAny>> {
        let py = host.py();
        if item.is_none()
            || !item.getattr("ref")?.eq(get(effect, "stack")?)?
            || !item.getattr("controller")?.eq(get(effect, "player")?)?
            || !item
                .getattr("context")?
                .call_method1("get", ("currently_resolving",))?
                .is(&PyBool::new(py, true))
            || !py
                .import("builtins")?
                .getattr("tuple")?
                .call1((item.getattr("targets")?,))?
                .eq(PyTuple::new(py, [get(effect, "card")?])?)?
        {
            return Err(invalid(
                "Inheritance attachment choice lost its resolving target",
            ));
        }
        let program = host
            .getattr("semantics")?
            .call_method1("get", (item.getattr("semantic_key")?,))?;
        let facts = Self::bound_facts(
            item,
            &program,
            &item.getattr("context")?.call_method1("get", (CONTEXT,))?,
        )?;
        if !facts.get_item(0)?.eq(rows(&get(effect, "counters")?)?)?
            || !facts.get_item(1)?.eq(rows(&get(effect, "equipment")?)?)?
        {
            return Err(invalid(
                "Inheritance attachment facts differ from the original paid source",
            ));
        }
        let cards = host.getattr("state")?.getattr("cards")?;
        let mut target = None;
        for card in cards.call_method0("values")?.try_iter()? {
            let card = card?;
            if card.getattr("ref")?.eq(get(effect, "card")?)?
                && card.getattr("zone")?.eq("battlefield")?
                && !card.getattr("phased_out")?.is_truthy()?
            {
                target = Some(card);
                break;
            }
        }
        let Some(target) = target else {
            return Ok(PyTuple::empty(py).into_any());
        };
        let legal = attr(
            py,
            "quorune.rules.attachment_actions",
            "equipment_attachment_is_legal",
        )?;
        let found = PyList::empty(py);
        for pair in facts.get_item(1)?.try_iter()? {
            let pair = pair?;
            let reference = pair.get_item(0)?;
            let identity = pair.get_item(1)?;
            for card in cards.call_method0("values")?.try_iter()? {
                let card = card?;
                if card.getattr("ref")?.eq(&reference)?
                    && card.getattr("zone")?.eq("battlefield")?
                    && !card.getattr("phased_out")?.is_truthy()?
                    && card.getattr("logical_object_id")?.eq(&identity)?
                {
                    if legal.call1((host, &card, &target))?.is_truthy()? {
                        found.append(&reference)?;
                    }
                    break;
                }
            }
        }
        py.import("builtins")?.getattr("tuple")?.call1((found,))
    }

    #[staticmethod]
    fn prepare_choice<'py>(
        operation: &Bound<'py, PyAny>,
        effect: &Bound<'py, PyAny>,
        context: &Bound<'py, PyAny>,
    ) -> PyResult<Bound<'py, PyAny>> {
        let py = effect.py();
        let required = [
            "op",
            "schema_version",
            "player",
            "card",
            "source",
            "counters",
            "equipment",
            "stack",
        ];
        if !map(effect)?
            || !exact_fields(effect, &required)?
            || !get(effect, "op")?.eq(operation)?
            || !get(effect, "schema_version")?.eq(1)?
            || !get(effect, "player")?.eq(context.getattr("actor")?)?
            || !get(effect, "stack")?.eq(context.getattr("stack_ref")?)?
            || !context
                .getattr("actor")?
                .eq(context.getattr("stack_controller")?)?
        {
            return Err(choice_error(
                py,
                "Inheritance lost its sealed source or target",
            ));
        }
        let query = context.getattr("query")?;
        let target = query.getattr("object")?.call(
            (get(effect, "card")?,),
            Some(&fields!(py, "zones" => ("battlefield",))),
        )?;
        let empty = PyTuple::empty(py).into_any();
        if target.is_none() {
            return continue_with(effect, "The target is unavailable.", &empty, &empty);
        }
        if operation.eq(OP)? {
            let first = fields!(py, "op" => "grant_keyword_until_end_of_turn", "card" => get(effect, "card")?, "keyword" => "Indestructible");
            let next = dict_copy(
                &attr(py, "quorune.replacement.immutable", "thaw_value")?.call1((effect,))?,
            )?;
            next.set_item(
                "op",
                if get(effect, "counters")?.is_truthy()? {
                    PLACE
                } else {
                    SELECT
                },
            )?;
            let effects =
                PyTuple::new(py, [frozen(first.as_any())?, frozen(next.as_any())?])?.into_any();
            return continue_with(
                effect,
                "Apply protection and copied counters before choosing an original Equipment.",
                &effects,
                &empty,
            );
        }
        if operation.eq(PLACE)? {
            let amounts = PyList::empty(py);
            for pair in effect.get_item("counters")?.try_iter()? {
                let pair = pair?;
                amounts.append(
                    attr(
                        py,
                        "quorune.semantic_runtime.intents",
                        "CounterPlacementAmount",
                    )?
                    .call1((pair.get_item(0)?, pair.get_item(1)?))?,
                )?;
            }
            let amount_tuple = py.import("builtins")?.getattr("tuple")?.call1((amounts,))?;
            let batch = attr(py, "quorune.semantic_runtime.intents", "PlaceCounterBatchIntent")?
                .call((), Some(&fields!(py, "actor" => context.getattr("actor")?, "object_ref" => target.getattr("ref")?,
                    "reason" => context.getattr("stack_label")?, "source_ref" => get(effect, "source")?,
                    "recipient_identity" => target.getattr("logical_object_id")?, "placements" => amount_tuple)))?;
            let next = dict_copy(
                &attr(py, "quorune.replacement.immutable", "thaw_value")?.call1((effect,))?,
            )?;
            next.set_item("op", SELECT)?;
            let effects = PyTuple::new(py, [frozen(next.as_any())?])?.into_any();
            let intents = PyTuple::new(py, [batch])?.into_any();
            return continue_with(
                effect,
                "Place the inherited counters together.",
                &effects,
                &intents,
            );
        }
        let offered = eligible(effect, &query)?;
        if !offered.is_truthy()? {
            return continue_with(effect, "No original Equipment can attach.", &empty, &empty);
        }
        if offered.len()? == 1 {
            let attach = fields!(py, "op" => "attach", "attachment_kind" => "equipment",
                "source" => offered.get_item(0)?, "target" => get(effect, "card")?);
            let effects = PyTuple::new(py, [frozen(attach.as_any())?])?.into_any();
            return continue_with(
                effect,
                "Attach the sole eligible original Equipment.",
                &effects,
                &empty,
            );
        }
        let choice = attr(py, "quorune.semantic_choices.model", "ObjectChoice")?.call(
            (),
            Some(&fields!(py,
            "field_name" => "objects", "legal_refs" => &offered, "zones" => ("battlefield",))),
        )?;
        let request = attr(
            py,
            "quorune.semantic_choices.model",
            "SemanticChoiceRequest",
        )?
        .call1((
            "Choose an Equipment that was attached to the sacrificed source.",
            choice,
        ))?;
        let continuation = dict_copy(effect)?;
        continuation.set_item("_offered", offered)?;
        attr(
            py,
            "quorune.semantic_choices.model",
            "SemanticChoicePreparation",
        )?
        .call1((request, frozen(continuation.as_any())?))
    }

    #[staticmethod]
    fn complete_choice<'py>(
        operation: &Bound<'py, PyAny>,
        continuation: &Bound<'py, PyAny>,
        response: &Bound<'py, PyAny>,
        query: &Bound<'py, PyAny>,
    ) -> PyResult<Bound<'py, PyAny>> {
        let py = response.py();
        let effect = continuation.getattr("effect")?;
        if !operation.eq(SELECT)?
            || !exact_fields(
                &effect,
                &[
                    "op",
                    "schema_version",
                    "player",
                    "card",
                    "source",
                    "counters",
                    "equipment",
                    "stack",
                    "_offered",
                ],
            )?
            || !eligible(&effect, query)?.eq(effect.get_item("_offered")?)?
        {
            return Err(choice_error(py, "The original Equipment options changed"));
        }
        let selected = get(response, "objects")?;
        if !(selected.is_instance_of::<PyList>() || selected.is_instance_of::<PyTuple>())
            || selected.len()? != 1
            || !effect
                .get_item("_offered")?
                .contains(selected.get_item(0)?)?
        {
            return Err(choice_error(
                py,
                "Choose exactly one legal original Equipment",
            ));
        }
        let attach = fields!(py, "op" => "attach", "attachment_kind" => "equipment",
            "source" => selected.get_item(0)?, "target" => effect.get_item("card")?);
        attr(
            py,
            "quorune.semantic_choices.model",
            "SemanticChoiceCompletion",
        )?
        .call(
            (),
            Some(&fields!(py, "prepend_effects" => PyTuple::new(py, [frozen(attach.as_any())?])?)),
        )
    }
}
