//! Versioned receipt for a public quantity locked when an original spell is cast.

pub const AMOUNT_FIELD: &str = "cast_locked_public_amount";
pub const COPY_FIELD: &str = "cast_locked_amount_copy_lineage";
pub const EFFECT_FIELD: &str = "cast_locked_amount_result";
pub const TEMPLATE: &str = "cast-locked-public-draw-life-v1";

#[cfg(any(feature = "python", test))]
fn cast_mana_shortfall(value: u64, paid: u64, own_cast: bool) -> Option<u64> {
    own_cast
        .then(|| value.saturating_sub(paid))
        .filter(|n| *n > 0)
}

fn gains_from_actual_exile(kind: &str, origin: &str, positive: bool) -> bool {
    kind == "spell" && origin == "exile" && positive
}

#[cfg(feature = "python")]
pub(crate) mod python {
    use super::{AMOUNT_FIELD, COPY_FIELD, EFFECT_FIELD, TEMPLATE, gains_from_actual_exile};
    use pyo3::exceptions::PyValueError;
    use pyo3::prelude::*;
    use pyo3::types::{PyDict, PyInt, PyList, PySet, PyString, PyTuple};

    const FIELDS: [&str; 7] = [
        "schema_version",
        "original_stack",
        "original_object",
        "program",
        "caster",
        "origin",
        "amount",
    ];
    const GRAMMAR: &str = concat!(
        r"Draw X cards, where X is (?P<query>.+?) as (?:you cast this spell|this spell was cast)[.] ",
        r"If this spell was cast from exile, you gain (?:(?P<twice>twice) |(?P<multiple>[2-9]) times )?X life[.]",
    );

    type Object<'py> = Bound<'py, PyAny>;

    struct Receipt<'py> {
        stack: Object<'py>,
        object: Object<'py>,
        program: Object<'py>,
        caster: Object<'py>,
        origin: Object<'py>,
        amount: Object<'py>,
    }

    fn invalid(message: &str) -> PyErr {
        PyValueError::new_err(message.to_owned())
    }

    fn text(value: &Object<'_>) -> PyResult<bool> {
        Ok(value.is_exact_instance_of::<PyString>() && value.is_truthy()?)
    }

    fn implementation_version(value: &Object<'_>) -> PyResult<bool> {
        Ok(value.is_exact_instance_of::<PyInt>() && value.eq(1)?)
    }

    fn mapping(value: &Object<'_>) -> PyResult<bool> {
        value.is_instance(&value.py().import("collections.abc")?.getattr("Mapping")?)
    }

    fn fields(value: &Object<'_>, expected: &[&str]) -> PyResult<bool> {
        if !mapping(value)? {
            return Ok(false);
        }
        let actual = value.py().get_type::<PySet>().call1((value,))?;
        if actual.len()? != expected.len() {
            return Ok(false);
        }
        for name in expected {
            if !actual.contains(name)? {
                return Ok(false);
            }
        }
        Ok(true)
    }

    fn optional<'py>(value: &Object<'py>, name: &str) -> PyResult<Object<'py>> {
        value.call_method1("get", (name,))
    }

    impl<'py> Receipt<'py> {
        fn validate(&self) -> PyResult<()> {
            for key in [
                &self.stack,
                &self.object,
                &self.program,
                &self.caster,
                &self.origin,
            ] {
                if !text(key)? {
                    return Err(invalid(
                        "The cast-locked amount has malformed original identity",
                    ));
                }
            }
            if !self.amount.is_exact_instance_of::<PyInt>() || self.amount.lt(0)? {
                return Err(invalid(
                    "The cast-locked amount must be a nonnegative integer",
                ));
            }
            Ok(())
        }

        fn wire(&self) -> PyResult<Bound<'py, PyDict>> {
            let value = PyDict::new(self.stack.py());
            value.set_item("schema_version", 1)?;
            for (name, item) in [
                ("original_stack", &self.stack),
                ("original_object", &self.object),
                ("program", &self.program),
                ("caster", &self.caster),
                ("origin", &self.origin),
                ("amount", &self.amount),
            ] {
                value.set_item(name, item)?;
            }
            Ok(value)
        }

        fn from_wire(value: &Object<'py>) -> PyResult<Self> {
            if !fields(value, &FIELDS)?
                || !implementation_version(&value.get_item("schema_version")?)?
            {
                return Err(invalid(
                    "The cast-locked amount requires its complete committed facts",
                ));
            }
            let receipt = Self {
                stack: value.get_item("original_stack")?,
                object: value.get_item("original_object")?,
                program: value.get_item("program")?,
                caster: value.get_item("caster")?,
                origin: value.get_item("origin")?,
                amount: value.get_item("amount")?,
            };
            receipt.validate()?;
            Ok(receipt)
        }
    }

    #[pyfunction]
    fn parse_cast_locked_draw_life<'py>(
        text: &Object<'py>,
        fullmatch: &Object<'py>,
        sub: &Object<'py>,
    ) -> PyResult<Option<(Object<'py>, u8)>> {
        let material =
            PyString::new(text.py(), " ").call_method1("join", (text.call_method0("split")?,))?;
        let matched = fullmatch.call1((GRAMMAR, material, 2))?;
        if matched.is_none() {
            return Ok(None);
        }
        let flags = PyDict::new(text.py());
        flags.set_item("flags", 2)?;
        let query = sub.call(
            (
                r"\byou controlled$",
                "you control",
                matched.get_item("query")?,
            ),
            Some(&flags),
        )?;
        let multiplier = if matched.get_item("twice")?.is_truthy()? {
            2
        } else if let Ok(value) = matched.get_item("multiple")?.extract::<String>() {
            value
                .parse()
                .map_err(|_| invalid("The cast-locked life multiplier is unavailable"))?
        } else {
            1
        };
        Ok(Some((query, multiplier)))
    }

    fn effect<'py>(
        py: Python<'py>,
        op: &str,
        payload: Bound<'py, PyDict>,
    ) -> PyResult<Bound<'py, PyDict>> {
        let result = PyDict::new(py);
        result.set_item("op", op)?;
        result.set_item("player", "$controller")?;
        result.set_item(EFFECT_FIELD, payload)?;
        Ok(result)
    }

    #[pyfunction]
    fn cast_locked_scoped_result_pair<'py>(
        aggregate: &Object<'py>,
        expected: &Object<'py>,
        multiplier: &Object<'py>,
    ) -> PyResult<Bound<'py, PyTuple>> {
        if !aggregate.eq(expected)? {
            return Err(invalid(
                "The cast-locked result requires the supported controlled creature power query",
            ));
        }
        cast_locked_result_pair(&aggregate.call_method0("to_dict")?, multiplier)
    }

    fn multiplier_in_scope(value: &Object<'_>) -> PyResult<bool> {
        Ok(value.is_exact_instance_of::<PyInt>() && value.ge(1)? && value.le(9)?)
    }

    #[pyfunction]
    fn cast_locked_result_pair<'py>(
        aggregate: &Object<'py>,
        multiplier: &Object<'py>,
    ) -> PyResult<Bound<'py, PyTuple>> {
        if !mapping(aggregate)? || !multiplier_in_scope(multiplier)? {
            return Err(invalid(
                "The cast-locked result requires its public aggregate and fixed life multiplier",
            ));
        }
        let py = aggregate.py();
        let draw = PyDict::new(py);
        draw.set_item("schema_version", 1)?;
        draw.set_item("aggregate", aggregate)?;
        let life = PyDict::new(py);
        life.set_item("schema_version", 1)?;
        life.set_item("multiplier", multiplier)?;
        life.set_item("origin", "exile")?;
        PyTuple::new(py, [effect(py, "draw", draw)?, effect(py, "life", life)?])
    }

    #[pyfunction]
    fn decode_cast_locked_result_pair<'py>(
        effects: &Object<'py>,
    ) -> PyResult<(Object<'py>, Object<'py>)> {
        let bad = || {
            invalid(
                "The cast-locked result requires its complete ordered draw and conditional life pair",
            )
        };
        if (!(effects.is_instance_of::<PyTuple>() || effects.is_instance_of::<PyList>()))
            || effects.len()? != 2
        {
            return Err(bad());
        }
        let draw = effects.get_item(0)?;
        let life = effects.get_item(1)?;
        let fields_effect = ["op", "player", EFFECT_FIELD];
        if !fields(&draw, &fields_effect)?
            || !fields(&life, &fields_effect)?
            || !draw.get_item("op")?.eq("draw")?
            || !life.get_item("op")?.eq("life")?
            || !draw.get_item("player")?.eq("$controller")?
            || !life.get_item("player")?.eq("$controller")?
        {
            return Err(bad());
        }
        let draw = draw.get_item(EFFECT_FIELD)?;
        let life = life.get_item(EFFECT_FIELD)?;
        if !fields(&draw, &["schema_version", "aggregate"])?
            || !fields(&life, &["schema_version", "multiplier", "origin"])?
            || !implementation_version(&draw.get_item("schema_version")?)?
            || !implementation_version(&life.get_item("schema_version")?)?
            || !life.get_item("origin")?.eq("exile")?
        {
            return Err(bad());
        }
        let aggregate = draw.get_item("aggregate")?;
        let multiplier = life.get_item("multiplier")?;
        if !mapping(&aggregate)? || !multiplier_in_scope(&multiplier)? {
            return Err(bad());
        }
        Ok((aggregate, multiplier))
    }

    #[pyfunction]
    fn cast_locked_amount_receipt<'py>(
        stack: &Object<'py>,
        object: &Object<'py>,
        program: &Object<'py>,
        caster: &Object<'py>,
        origin: &Object<'py>,
        amount: &Object<'py>,
    ) -> PyResult<Bound<'py, PyDict>> {
        let receipt = Receipt {
            stack: stack.clone(),
            object: object.clone(),
            program: program.clone(),
            caster: caster.clone(),
            origin: origin.clone(),
            amount: amount.clone(),
        };
        receipt.validate()?;
        receipt.wire()
    }

    #[pyfunction]
    fn cast_locked_copy_fields_native<'py>(context: &Object<'py>) -> PyResult<Bound<'py, PyDict>> {
        let result = PyDict::new(context.py());
        if !context.contains(AMOUNT_FIELD)? {
            if context.contains(COPY_FIELD)? {
                return Err(invalid(
                    "Cast-locked copy lineage requires its original receipt",
                ));
            }
            return Ok(result);
        }
        let fact = Receipt::from_wire(&context.get_item(AMOUNT_FIELD)?)?;
        if !context
            .call_method1("get", (COPY_FIELD, &fact.stack))?
            .eq(&fact.stack)?
        {
            return Err(invalid(
                "Cast-locked copy lineage disagrees with the original spell",
            ));
        }
        result.set_item(AMOUNT_FIELD, fact.wire()?)?;
        result.set_item(COPY_FIELD, fact.stack)?;
        Ok(result)
    }

    fn live_parent<'py>(
        stack: &Object<'py>,
        reference: &Object<'py>,
    ) -> PyResult<Option<Object<'py>>> {
        for row in stack.try_iter()? {
            let row = row?;
            if row.getattr("ref")?.eq(reference)? {
                return Ok(Some(row));
            }
        }
        Ok(None)
    }

    fn validate_lineage<'py>(
        fact: &Receipt<'py>,
        item: &Object<'py>,
        card: &Object<'py>,
        stack: &Object<'py>,
    ) -> PyResult<String> {
        let context = item.getattr("context")?;
        if card.is_none()
            || !card.getattr("zone")?.eq("stack")?
            || !fact.program.eq(item.getattr("semantic_key")?)?
        {
            return Err(invalid(
                "The cast-locked amount lost its spell and program identity",
            ));
        }
        let kind: String = item.getattr("kind")?.extract()?;
        let reference = item.getattr("ref")?;
        let copied = card.getattr("is_spell_copy")?.is_truthy()?;
        if kind == "spell" && !copied {
            if !fact.stack.eq(&reference)?
                || !fact.object.eq(card.getattr("logical_object_id")?)?
                || !fact.caster.eq(item.getattr("controller")?)?
                || !fact.origin.eq(optional(&context, "cast_origin")?)?
                || context.contains(COPY_FIELD)?
            {
                return Err(invalid(
                    "The cast-locked amount changed its original cast facts",
                ));
            }
        } else if kind == "spell_copy" && copied && !fact.stack.eq(&reference)? {
            let root = optional(&context, COPY_FIELD)?;
            let parent = optional(&context, "copied_from_stack")?;
            if (!root.is_none() && !root.eq(&fact.stack)?)
                || (root.is_none() && parent.is_none())
                || (!parent.is_none() && (!text(&parent)? || parent.eq(reference)?))
            {
                return Err(invalid(
                    "The cast-locked amount copy lost its authoritative lineage",
                ));
            }
            if !parent.is_none()
                && let Some(live) = live_parent(stack, &parent)?
                && (!fact.program.eq(live.getattr("semantic_key")?)?
                    || !fact
                        .wire()?
                        .eq(optional(&live.getattr("context")?, AMOUNT_FIELD)?)?)
            {
                return Err(invalid(
                    "The cast-locked amount contradicts its live parent spell",
                ));
            }
        } else {
            return Err(invalid(
                "The cast-locked amount requires the original cast or its spell copy",
            ));
        }
        Ok(kind)
    }

    #[pyfunction]
    fn bind_cast_locked_amount_native<'py>(
        item: &Object<'py>,
        resolving_card: &Object<'py>,
        stack: &Object<'py>,
        effect: &Object<'py>,
    ) -> PyResult<Option<Bound<'py, PyDict>>> {
        let context = item.getattr("context")?;
        let fact = Receipt::from_wire(&optional(&context, AMOUNT_FIELD)?)?;
        let kind = validate_lineage(&fact, item, resolving_card, stack)?;
        let op = effect.get_item("op")?;
        let player = item.getattr("controller")?;
        let output = PyDict::new(item.py());
        if op.eq("draw")? {
            output.set_item("op", "draw")?;
            output.set_item("player", player)?;
            output.set_item("count", fact.amount)?;
            output.set_item("private", true)?;
            return Ok(Some(output));
        }
        if !op.eq("life")? {
            return Err(invalid(
                "The cast-locked amount has no such resolving result",
            ));
        }
        let multiplier = effect.get_item(EFFECT_FIELD)?.get_item("multiplier")?;
        if !multiplier_in_scope(&multiplier)? {
            return Err(invalid("The cast-locked life multiplier is invalid"));
        }
        if !gains_from_actual_exile(
            &kind,
            fact.origin.cast::<PyString>()?.to_str()?,
            fact.amount.gt(0)?,
        ) {
            return Ok(None);
        }
        output.set_item("op", "life")?;
        output.set_item("player", player)?;
        output.set_item("delta", fact.amount.mul(multiplier)?)?;
        Ok(Some(output))
    }

    #[pyfunction]
    fn cast_mana_value_dependencies_native<'py>(
        effects: &Object<'py>,
        mechanics: &Object<'py>,
        event: &Object<'py>,
        runtime: bool,
        read_specs: &Object<'py>,
        origin: &Object<'py>,
        scalar_mechanic: &str,
        mana_mechanic: &str,
        scalar_capability: &str,
        mana_capability: &str,
    ) -> PyResult<Bound<'py, PyTuple>> {
        let mut selected = false;
        for spec in read_specs.call1((effects,))?.try_iter()? {
            if spec?.getattr("origin")?.is(origin) {
                selected = true;
                if runtime {
                    break;
                }
            }
        }
        let py = effects.py();
        if !selected {
            if mechanics.contains(mana_mechanic)? {
                return Err(invalid(
                    "Cast mana-value marker lacks its represented scalar",
                ));
            }
            return Ok(PyTuple::empty(py));
        }
        if runtime {
            if !event.eq("spell.cast")? {
                return Err(invalid(
                    "Cast spell mana-value scalars require their normalized cast occurrence",
                ));
            }
        } else {
            let owners = py.get_type::<PySet>().call1((mechanics,))?;
            if !owners.contains(scalar_mechanic)? || !owners.contains(mana_mechanic)? {
                return Err(invalid(
                    "Cast spell values require their complete scalar owner",
                ));
            }
        }
        PyTuple::new(py, [mana_capability, scalar_capability])
    }

    fn amount_error(error_type: &Object<'_>, detail: &str) -> PyErr {
        error_type
            .call1((detail,))
            .map_or_else(|error| error, PyErr::from_value)
    }

    #[pyfunction]
    fn committed_cast_mana_value_native<'py>(
        item: &Object<'py>,
        error_type: &Object<'py>,
    ) -> PyResult<Bound<'py, PyDict>> {
        let outer = item.getattr("context")?;
        if !mapping(&outer)? {
            return Err(amount_error(
                error_type,
                "Cast spell information requires its original cast event",
            ));
        }
        let context = outer.call_method1("get", ("event_context", &outer))?;
        if !mapping(&context)? || !optional(&outer, "event")?.eq("spell.cast")? {
            return Err(amount_error(
                error_type,
                "Cast spell information requires its original cast event",
            ));
        }
        let version = optional(&context, "schema_version")?;
        if !version.is_exact_instance_of::<PyInt>() || !version.ge(3)? || !version.le(8)? {
            return Err(amount_error(
                error_type,
                "Cast spell mana value requires complete normalized cast facts",
            ));
        }
        let keys = ["logical_object_id", "stack", "player"];
        for key in keys {
            if !text(&optional(&context, key)?)? {
                return Err(amount_error(
                    error_type,
                    "Cast spell identity is unavailable",
                ));
            }
        }
        let amount = optional(&context, "mana_value")?;
        let is_float = amount.is_exact_instance_of::<pyo3::types::PyFloat>();
        if (!amount.is_exact_instance_of::<PyInt>() && !is_float)
            || amount.lt(0)?
            || (is_float && !amount.call_method0("is_integer")?.is_truthy()?)
        {
            return Err(amount_error(
                error_type,
                "Cast spell mana value must be a known nonnegative integer",
            ));
        }
        let py = item.py();
        let result = PyDict::new(py);
        for key in keys {
            result.set_item(key, context.get_item(key)?)?;
        }
        result.set_item("mana_value", py.get_type::<PyInt>().call1((amount,))?)?;
        Ok(result)
    }

    #[pyfunction]
    fn cast_locked_node_dependencies_native<'py>(
        effects: &Object<'py>,
        target: &Object<'py>,
        mechanics: &Object<'py>,
        aggregate_reader: &Object<'py>,
        expected: &Object<'py>,
        base_capabilities: &Object<'py>,
        draw_mechanic: &str,
        life_mechanic: &str,
    ) -> PyResult<Option<Bound<'py, PyTuple>>> {
        if !target.is_none() {
            return Ok(None);
        }
        let py = effects.py();
        let mechanics = py.get_type::<PySet>().call1((mechanics,))?;
        if !mechanics.contains(draw_mechanic)? || !mechanics.contains(life_mechanic)? {
            return Ok(None);
        }
        let (wire, _) = decode_cast_locked_result_pair(effects)?;
        let actual = aggregate_reader.call1((wire,))?;
        if !actual.eq(expected.call0()?)? {
            return Err(invalid(
                "The cast-locked result requires its exact supported public aggregate",
            ));
        }
        let mut dependencies = Vec::new();
        for id in actual.getattr("capability_dependencies")?.try_iter()? {
            dependencies.push(id?);
        }
        for id in base_capabilities.try_iter()? {
            dependencies.push(id?);
        }
        Ok(Some(PyTuple::new(py, dependencies)?))
    }

    #[pyfunction]
    fn cast_locked_promotion_native<'py>(
        program: &Object<'py>,
        required: &Object<'py>,
        independently_required: &Object<'py>,
    ) -> PyResult<bool> {
        let py = program.py();
        let cast_locked = py.get_type::<PySet>().call1((independently_required,))?;
        let published = program.getattr("capability_dependencies")?;
        Ok(cast_locked
            .call_method1("issubset", (required,))?
            .is_truthy()?
            && cast_locked
                .call_method1("issubset", (published,))?
                .is_truthy()?)
    }

    #[pyfunction]
    fn cast_locked_program_frame_native<'py>(
        program: &Object<'py>,
        nested: &Object<'py>,
        check_source: &Object<'py>,
        require_admission: bool,
    ) -> PyResult<bool> {
        let provenance = program.getattr("provenance")?;
        let template = optional(&provenance, "template_id")?;
        let effects = program.getattr("effects")?;
        let handlers = program.getattr("handlers")?;
        if !template.eq(TEMPLATE)?
            && !nested
                .call1(((&effects, &handlers), EFFECT_FIELD))?
                .is_truthy()?
        {
            return Ok(false);
        }
        if !template.eq(TEMPLATE)?
            || !program.getattr("event")?.eq("resolve")?
            || !program.getattr("active_zone")?.eq("stack")?
            || !program
                .getattr("ability_id")?
                .call_method1("startswith", ("spell:",))?
                .is_truthy()?
            || handlers.is_truthy()?
            || !program.getattr("cost_schema")?.is_none()
            || !program.getattr("event_condition")?.is_none()
            || !program.getattr("trigger_limit")?.is_none()
        {
            return Err(invalid(
                "A cast-locked amount requires its original ordinary untargeted spell",
            ));
        }
        if require_admission && !check_source.call1((program,))?.is_truthy()? {
            return Err(invalid(
                "A cast-locked amount requires declared complete source admission",
            ));
        }
        Ok(true)
    }

    #[pyfunction]
    fn check_new_cast_locked_amount_native<'py>(
        item: &Object<'py>,
        card: &Object<'py>,
        trusted: bool,
    ) -> PyResult<()> {
        let context = item.getattr("context")?;
        if !trusted
            || !item.getattr("kind")?.eq("spell")?
            || !item
                .getattr("card_object_id")?
                .eq(card.getattr("object_id")?)?
            || !card.getattr("zone")?.eq("stack")?
            || context.contains(AMOUNT_FIELD)?
            || context.contains(COPY_FIELD)?
        {
            return Err(invalid(
                "A cast-locked amount requires the newly committed original spell",
            ));
        }
        Ok(())
    }

    #[pyfunction]
    fn check_resolving_cast_locked_amount_native<'py>(
        item: &Object<'py>,
        program: &Object<'py>,
        effect: &Object<'py>,
        trusted: bool,
    ) -> PyResult<()> {
        let resolving = optional(&item.getattr("context")?, "currently_resolving")?;
        if !trusted
            || item.getattr("targets")?.is_truthy()?
            || !resolving.is_exact_instance_of::<pyo3::types::PyBool>()
            || !resolving.is_truthy()?
            || !program.getattr("effects")?.contains(effect)?
        {
            return Err(invalid(
                "A cast-locked result requires its original trusted resolving spell",
            ));
        }
        Ok(())
    }

    #[pyfunction]
    fn native_announced_token_threshold_match(text: &str) -> bool {
        let material = text.split_whitespace().collect::<Vec<_>>().join(" ");
        material.eq_ignore_ascii_case(concat!(
            "Create X 2/2 white Soldier creature tokens with vigilance. ",
            "If X is 10 or more, also create X 4/4 white Angel creature tokens with flying and vigilance.",
        ))
    }

    #[pyfunction]
    fn native_announced_token_threshold_branch_count(value: &Object<'_>) -> PyResult<usize> {
        if !value.is_exact_instance_of::<PyInt>() || value.lt(0)? {
            return Err(invalid("Token creation requires a committed nonnegative X"));
        }
        if value.eq(0)? {
            return Ok(0);
        }
        Ok(if value.ge(10)? { 2 } else { 1 })
    }

    #[pyfunction]
    fn is_dragon_cast_life_gain_mana_tail(text: &str) -> bool {
        text.eq_ignore_ascii_case(
            "When you spend this mana to cast a Dragon creature spell, you gain 2 life.",
        )
    }

    #[pyfunction]
    fn is_creature_entry_counter_mana_tail(text: &str) -> bool {
        text.eq_ignore_ascii_case(concat!(
            "If this mana is spent to cast a creature spell, ",
            "that creature enters with an additional +1/+1 counter on it."
        ))
    }

    #[pyfunction]
    fn native_announced_inset_text(text: &str, regex: &Object<'_>) -> PyResult<bool> {
        const INSET: &str = concat!(
            r"(?:Aftermath\s+)?(?:Each opponent loses X life|Target player gains X life|",
            r"Investigate X times|Each non-Dragon creature gets -X/-X until end of turn|",
            r"Create X \d+/\d+ (?:white|blue|black|red|green) [A-Za-z-]+ creature tokens)\.",
        );
        Ok(!regex
            .call_method1("fullmatch", (INSET, text, regex.getattr("I")?))?
            .is_none())
    }

    #[pyfunction]
    fn native_announced_random_discard_count(
        announced: &Object<'_>,
        count: &Object<'_>,
    ) -> PyResult<bool> {
        if !announced.is_exact_instance_of::<PyInt>()
            || !count.is_exact_instance_of::<PyInt>()
            || !announced.eq(count)?
            || announced.lt(0)?
        {
            return Err(PyValueError::new_err(
                "Random hand selection requires the announced X",
            ));
        }
        announced.gt(0)
    }

    #[pyfunction]
    fn native_announced_radiation_stat_projection(text: &str) -> Option<&'static str> {
        let material = text.split_whitespace().collect::<Vec<_>>().join(" ");
        material
            .eq_ignore_ascii_case(concat!(
                "Each creature gets twice -X/-X until end of turn. ",
                "Each player gets X rad counters.",
            ))
            .then_some(concat!(
                "Each creature gets -twice X/-twice X until end of turn. ",
                "Each player gets X rad counters.",
            ))
    }

    #[pyfunction]
    fn is_committed_snow_mana_search_life_text(text: &str) -> bool {
        let text = text
            .strip_suffix(" ({S} is mana from a snow source.)")
            .unwrap_or(text);
        text.eq_ignore_ascii_case(concat!(
            "Search your library for a snow permanent card, a legendary card, or a Saga card, ",
            "reveal it, put it into your hand, then shuffle. ",
            "You gain 1 life for each {S} spent to cast this spell."
        ))
    }

    #[pyfunction]
    fn count_committed_snow_mana(payments: &Object<'_>) -> PyResult<usize> {
        let mut amount = 0usize;
        for payment in payments.try_iter()? {
            for row in payment?.getattr("units")?.try_iter()? {
                let row = row?;
                let snow = row.get_item(0)?.getattr("snow")?;
                let count = row.get_item(1)?;
                if !snow.is_exact_instance_of::<pyo3::types::PyBool>()
                    || !count.is_exact_instance_of::<PyInt>()
                    || !count.gt(0)?
                {
                    return Err(invalid(
                        "Snow mana life requires committed positive mana units",
                    ));
                }
                if snow.is_truthy()? {
                    amount = amount
                        .checked_add(count.extract::<usize>()?)
                        .ok_or_else(|| invalid("Committed snow mana exceeds its integer range"))?;
                }
            }
        }
        Ok(amount)
    }

    #[pyfunction]
    fn bind_cast_snow_mana_life<'py>(
        item: &Object<'py>,
        resolving_card: &Object<'py>,
        stack: &Object<'py>,
    ) -> PyResult<Option<Bound<'py, PyDict>>> {
        if item.getattr("kind")?.eq("spell_copy")? {
            return Ok(None);
        }
        let fact = Receipt::from_wire(&optional(&item.getattr("context")?, AMOUNT_FIELD)?)?;
        if validate_lineage(&fact, item, resolving_card, stack)? != "spell" || !fact.amount.gt(0)? {
            return Ok(None);
        }
        let output = PyDict::new(item.py());
        output.set_item("op", "life")?;
        output.set_item("player", item.getattr("controller")?)?;
        output.set_item("delta", fact.amount)?;
        Ok(Some(output))
    }

    #[pyfunction]
    fn controlled_cast_shortfall_native(
        cast: &Object<'_>,
        controller: &str,
    ) -> PyResult<Option<u64>> {
        let paid = cast.getattr("mana_spent_total")?;
        let value = cast.getattr("mana_value")?;
        if paid.is_none() || value.is_none() {
            return Ok(None);
        }
        if !paid.is_exact_instance_of::<PyInt>()
            || !value.is_exact_instance_of::<pyo3::types::PyFloat>()
            || !value.call_method0("is_integer")?.is_truthy()?
        {
            return Err(PyValueError::new_err("Invalid normalized cast quantities"));
        }
        Ok(super::cast_mana_shortfall(
            value.call_method0("__int__")?.extract()?,
            paid.extract()?,
            cast.getattr("controller")?.eq(controller)?,
        ))
    }

    pub(crate) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
        module.add_function(wrap_pyfunction!(controlled_cast_shortfall_native, module)?)?;
        module.add_function(wrap_pyfunction!(native_announced_inset_text, module)?)?;
        module.add_function(wrap_pyfunction!(
            native_announced_random_discard_count,
            module
        )?)?;
        module.add_function(wrap_pyfunction!(
            is_committed_snow_mana_search_life_text,
            module
        )?)?;
        module.add_function(wrap_pyfunction!(count_committed_snow_mana, module)?)?;
        module.add_function(wrap_pyfunction!(bind_cast_snow_mana_life, module)?)?;
        module.add_function(wrap_pyfunction!(
            native_announced_radiation_stat_projection,
            module
        )?)?;
        module.add_function(wrap_pyfunction!(
            is_creature_entry_counter_mana_tail,
            module
        )?)?;
        module.add_function(wrap_pyfunction!(
            is_dragon_cast_life_gain_mana_tail,
            module
        )?)?;
        module.add_function(wrap_pyfunction!(
            native_announced_token_threshold_match,
            module
        )?)?;
        module.add_function(wrap_pyfunction!(
            native_announced_token_threshold_branch_count,
            module
        )?)?;
        module.add_function(wrap_pyfunction!(
            cast_mana_value_dependencies_native,
            module
        )?)?;
        module.add_function(wrap_pyfunction!(committed_cast_mana_value_native, module)?)?;
        module.add_function(wrap_pyfunction!(
            cast_locked_node_dependencies_native,
            module
        )?)?;
        module.add_function(wrap_pyfunction!(cast_locked_promotion_native, module)?)?;
        module.add_function(wrap_pyfunction!(cast_locked_program_frame_native, module)?)?;
        module.add_function(wrap_pyfunction!(
            check_new_cast_locked_amount_native,
            module
        )?)?;
        module.add_function(wrap_pyfunction!(
            check_resolving_cast_locked_amount_native,
            module
        )?)?;
        module.add("CAST_LOCKED_AMOUNT_FIELD", AMOUNT_FIELD)?;
        module.add("CAST_LOCKED_COPY_FIELD", COPY_FIELD)?;
        module.add("CAST_LOCKED_RESULT_FIELD", EFFECT_FIELD)?;
        module.add("CAST_LOCKED_TEMPLATE", TEMPLATE)?;
        module.add_function(wrap_pyfunction!(parse_cast_locked_draw_life, module)?)?;
        module.add_function(wrap_pyfunction!(cast_locked_result_pair, module)?)?;
        module.add_function(wrap_pyfunction!(cast_locked_scoped_result_pair, module)?)?;
        module.add_function(wrap_pyfunction!(decode_cast_locked_result_pair, module)?)?;
        module.add_function(wrap_pyfunction!(cast_locked_amount_receipt, module)?)?;
        module.add_function(wrap_pyfunction!(cast_locked_copy_fields_native, module)?)?;
        module.add_function(wrap_pyfunction!(bind_cast_locked_amount_native, module)?)?;
        Ok(())
    }
}

#[cfg(test)]
mod tests {
    use super::gains_from_actual_exile;

    #[test]
    fn only_positive_controlled_cast_shortfalls_trigger() {
        use super::cast_mana_shortfall;
        assert_eq!(cast_mana_shortfall(5, 2, true), Some(3));
        assert_eq!(cast_mana_shortfall(5, 0, true), Some(5));
        assert_eq!(cast_mana_shortfall(5, 5, true), None);
        assert_eq!(cast_mana_shortfall(5, 6, true), None);
        assert_eq!(cast_mana_shortfall(5, 2, false), None);
    }

    #[test]
    fn an_inherited_amount_never_turns_a_copy_into_an_exile_cast() {
        assert!(gains_from_actual_exile("spell", "exile", true));
        assert!(!gains_from_actual_exile("spell_copy", "exile", true));
        assert!(!gains_from_actual_exile("spell", "hand", true));
        assert!(!gains_from_actual_exile("spell", "exile", false));
    }
}
