//! Closed opponent mana payment templates, quotes, and authoritative actor binding.

use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use pyo3::types::{PyBool, PyDict, PyInt, PyList, PyString};

use crate::python_affected_sacrifice_alternative::AffectedSacrificeAlternative;
use np_python_bridge::python_scalar_bridge::{
    Value, attr, call, dict_copy, exact_fields, exact_int, fields, get, map, sequence, string,
    truth, tuple, values,
};

const OWNER: &str = "quorune.rules.opponent_event_mana_payment";
const CAST: &str = "quorune.rules.opponent_cast_copy_payment";
const ATTACK: &str = "quorune.rules.attacker_mana_payment";
const FIXED: &str = "quorune.fixed_effect_payment";
const IMMUTABLE: &str = "quorune.replacement.immutable";
const FIELD: &str = "opponent_event_mana_payment_version";
const WRAPPER: &str = "offer_optional_mana_payment";
const AWARD: &str = "$controller";
const PLAYER: &str = "$context.player";
const CASTER: &str = "$context.controller";

fn error(message: &str) -> PyErr {
    PyValueError::new_err(message.to_owned())
}

fn frozen<'py>(raw: &Value<'py>) -> PyResult<Value<'py>> {
    call(raw.py(), IMMUTABLE, "FrozenMap", (raw,), None)
}

fn equal(left: &Value<'_>, right: &Value<'_>) -> PyResult<bool> {
    frozen(left)?.eq(frozen(right)?)
}

fn empty(value: &Value<'_>) -> PyResult<bool> {
    Ok(sequence(value) && !truth(value)?)
}

fn exact_text(value: &Value<'_>) -> PyResult<bool> {
    Ok(value.get_type().is(&value.py().get_type::<PyString>()) && truth(value)?)
}

fn seat(value: &Value<'_>) -> PyResult<bool> {
    Ok(exact_text(value)? && !truth(&value.call_method1("startswith", ("$",))?)?)
}

fn is_cast_copy(child: &Value<'_>) -> PyResult<bool> {
    truth(&call(
        child.py(),
        CAST,
        "is_optional_cast_copy_result",
        (child,),
        None,
    )?)
}

fn is_attacker(effect: &Value<'_>) -> PyResult<bool> {
    truth(&call(
        effect.py(),
        ATTACK,
        "is_attacker_payment",
        (effect,),
        None,
    )?)
}

fn marked_power(effect: &Value<'_>) -> PyResult<bool> {
    Ok(map(effect)? && exact_int(&get(effect, FIELD)?, 2)?)
}

fn payer_event(child: &Value<'_>) -> PyResult<&'static str> {
    let op = get(child, "op")?;
    Ok(
        if op.eq("draw")?
            || op.eq("offer_draw")?
            || is_cast_copy(child)?
            || (op.eq("lose_life")? && get(child, "player")?.eq(CASTER)?)
        {
            "spell.cast"
        } else {
            "card.drawn"
        },
    )
}

fn cast_condition<'py>(py: Python<'py>) -> PyResult<Value<'py>> {
    Ok(
        fields!(py, "field" => "controller", "op" => "ne", "value" => "$source.controller")
            .into_any(),
    )
}

fn excludes_creatures<'py>(py: Python<'py>) -> PyResult<Value<'py>> {
    let term = fields!(py, "field" => "types", "op" => "contains_any", "value" => PyList::new(py, ["creature"])?);
    Ok(fields!(py, "not" => term).into_any())
}

fn includes_creatures<'py>(py: Python<'py>) -> PyResult<Value<'py>> {
    Ok(
        fields!(py, "field" => "types", "op" => "contains_any", "value" => PyList::new(py, ["creature"])?)
            .into_any(),
    )
}

fn matches_condition(
    event: &Value<'_>,
    condition: &Value<'_>,
    child: &Value<'_>,
) -> PyResult<bool> {
    if !map(condition)? {
        return Ok(false);
    }
    let py = condition.py();
    let op = get(child, "op")?;
    if is_cast_copy(child)? {
        return Ok(event.eq("spell.cast")?
            && equal(
                condition,
                &call(py, CAST, "opponent_instant_or_sorcery_condition", (), None)?,
            )?);
    }
    if event.eq("creature.attacks")? {
        return Ok(op.eq("create_token")?
            && equal(
                condition,
                &call(py, ATTACK, "defended_attack_condition", (), None)?,
            )?);
    }
    if op.eq("lose_life")? && payer_event(child)? == "spell.cast" {
        let noncreature =
            fields!(py, "all" => PyList::new(py, [cast_condition(py)?, excludes_creatures(py)?])?);
        let creature =
            fields!(py, "all" => PyList::new(py, [cast_condition(py)?, includes_creatures(py)?])?);
        return Ok(event.eq("spell.cast")?
            && (equal(condition, &cast_condition(py)?)?
                || equal(condition, noncreature.as_any())?
                || equal(condition, creature.as_any())?));
    }
    if op.eq("offer_draw")? {
        let combined =
            fields!(py, "all" => PyList::new(py, [cast_condition(py)?, excludes_creatures(py)?])?);
        return Ok(event.eq("spell.cast")?
            && (equal(condition, &cast_condition(py)?)? || equal(condition, combined.as_any())?));
    }
    let draw = fields!(py, "field" => "player", "op" => "ne", "value" => "$source.controller");
    Ok(event.eq("card.drawn")? && equal(condition, draw.as_any())?)
}

fn source_condition(py: Python<'_>) -> PyResult<Value<'_>> {
    let history = call(
        py,
        "quorune.public_history_query_model",
        "PublicHistoryQuerySpec",
        ("spell_cast",),
        Some(&fields!(py, "excluded_types" => ("creature",))),
    )?;
    let ordinal = call(
        py,
        "quorune.spell_history_ordinal_model",
        "QualifiedSpellOrdinalSpec",
        (history, 1),
        None,
    )?;
    let terms = PyList::new(
        py,
        [
            cast_condition(py)?,
            excludes_creatures(py)?,
            ordinal.call_method0("to_condition")?,
        ],
    )?;
    Ok(fields!(py, "all" => terms).into_any())
}

fn declined_draw<'py>(beneficiary: &Value<'py>) -> PyResult<Bound<'py, PyDict>> {
    Ok(
        fields!(beneficiary.py(), "op" => "draw", "player" => beneficiary, "count" => 1, "private" => true),
    )
}

fn price<'py>(amount: &Value<'py>) -> PyResult<Value<'py>> {
    let text = format!("{{{}}}", amount.str()?.to_string_lossy());
    call(
        amount.py(),
        "quorune.util",
        "mana_cost_to_vector",
        (text,),
        None,
    )?
    .get_item(0)
}

fn spec<'py>(cost: &Value<'py>, version: &Value<'py>) -> PyResult<Value<'py>> {
    let kwargs = fields!(cost.py(), "requirements" => cost, "schema_version" => version);
    call(
        cost.py(),
        FIXED,
        "FixedEffectPaymentSpec",
        ("mana",),
        Some(&kwargs),
    )
}

fn payment_template<'py>(
    amount: &Value<'py>,
    child: &Value<'py>,
    attacker: bool,
) -> PyResult<Value<'py>> {
    let py = amount.py();
    let cost = price(amount)?;
    let spec = spec(&cost, &call(py, "builtins", "int", (2,), None)?)?;
    let wrapper = fields!(py, "op" => WRAPPER, "schema_version" => 2, "beneficiary" => AWARD,
        "cost" => cost, "payment" => spec.call_method0("to_dict")?, "effects" => PyList::empty(py),
        "declined_effects" => PyList::new(py, [child])?);
    if attacker {
        wrapper.set_item(FIELD, attr(py, ATTACK, "ATTACKER_MANA_PAYMENT_VERSION")?)?;
        wrapper.set_item("player", attr(py, ATTACK, "ATTACKER_PAYER_REFERENCE")?)?;
    } else {
        wrapper.set_item(FIELD, 1)?;
        wrapper.set_item(
            "player",
            if payer_event(child)? == "spell.cast" {
                CASTER
            } else {
                PLAYER
            },
        )?;
    }
    Ok(wrapper.into_any())
}

fn power_template(py: Python<'_>) -> PyResult<Value<'_>> {
    let source_power = attr(py, OWNER, "SOURCE_POWER_PRICE")?.call_method0("to_dict")?;
    let child = declined_draw(&string(py, AWARD))?;
    let wrapper = fields!(py, "op" => WRAPPER, "schema_version" => 2, "player" => CASTER,
        "beneficiary" => AWARD, "effects" => PyList::empty(py), "source_power" => source_power,
        "declined_effects" => PyList::new(py, [child])?);
    wrapper.set_item(FIELD, 2)?;
    Ok(wrapper.into_any())
}

fn power_capabilities<'py>(effect: &Value<'py>) -> PyResult<Value<'py>> {
    let py = effect.py();
    let scalar = "quorune.scalar_effect_amount_model";
    let invalid = || error("A source-power payment requires its one original unpaid draw");
    if !marked_power(effect)?
        || !get(effect, "schema_version")?
            .get_type()
            .is(&py.get_type::<PyInt>())
        || !equal(effect, &power_template(py)?)?
    {
        return Err(invalid());
    }
    let child = get(effect, "declined_effects")?.get_item(0)?;
    let amount = attr(py, scalar, "ScalarEffectAmountSpec")?
        .call_method1("from_dict", (get(effect, "source_power")?,))?;
    if !exact_int(&get(&child, "count")?, 1)?
        || !get(&child, "private")?.is(&PyBool::new(py, true))
        || !amount.eq(attr(py, OWNER, "SOURCE_POWER_PRICE")?)?
    {
        return Err(invalid());
    }
    tuple(
        py,
        &[
            attr(py, OWNER, "OPPONENT_SOURCE_POWER_MANA_CAPABILITY")?,
            attr(py, OWNER, "OPPONENT_EVENT_MANA_PAYMENT_CAPABILITY")?,
            attr(py, FIXED, "FIXED_EFFECT_PAYMENT_CAPABILITY")?,
            attr(py, scalar, "SCALAR_AMOUNT_CAPABILITY")?,
            attr(
                py,
                "quorune.spell_history_ordinal_model",
                "QUALIFIED_SPELL_ORDINAL_CAPABILITY",
            )?,
            string(py, "zone.draw.library_to_hand"),
        ],
    )
}

fn materialize_power<'py>(
    host: &Value<'py>,
    effect: &Value<'py>,
    item: &Value<'py>,
) -> PyResult<Value<'py>> {
    let py = effect.py();
    power_capabilities(effect)?;
    let beneficiary = item.getattr("controller")?;
    let context = item.getattr("context")?;
    let payer = get(&context, "controller")?;
    if !item.getattr("kind")?.eq("triggered_ability")?
        || !get(&context, "event")?.eq("spell.cast")?
        || !exact_text(&payer)?
        || beneficiary.eq(&payer)?
    {
        return Err(error(
            "A source-power payment requires the original opposing spell caster",
        ));
    }
    let amount = call(
        py,
        "quorune.scalar_effect_amounts",
        "resolve_scalar_effect_amount",
        (host, effect.get_item("source_power")?, item),
        Some(&fields!(py, "use_phased_source_lki" => true)),
    )?;
    let cost = price(&amount)?;
    let spec = spec(
        &cost,
        &attr(py, FIXED, "OPPONENT_SOURCE_POWER_MANA_PRICE_VERSION")?,
    )?;
    let child = declined_draw(&beneficiary)?;
    let wrapper = fields!(py, "op" => effect.get_item("op")?, "schema_version" => 2, "player" => payer,
        "beneficiary" => beneficiary, "effects" => PyList::empty(py), "cost" => cost,
        "payment" => spec.call_method0("to_dict")?, "declined_effects" => PyList::new(py, [child])?);
    wrapper.set_item(FIELD, 2)?;
    Ok(wrapper.into_any())
}

fn unpaid<'py>(
    child: &Value<'py>,
    beneficiary: &Value<'py>,
    payer: &Value<'py>,
    resolved: bool,
) -> PyResult<Value<'py>> {
    let py = child.py();
    if is_cast_copy(child)? {
        return call(
            py,
            CAST,
            "validate_optional_cast_copy_result",
            (child,),
            Some(&fields!(py, "beneficiary" => beneficiary, "resolved" => resolved)),
        );
    }
    if get(child, "op")?.eq("lose_life")? {
        let target_player = get(child, "player")?;
        let amount = get(child, "amount")?;
        let player_ok = if resolved {
            target_player.eq(payer)?
        } else {
            target_player.eq(CASTER)? || target_player.eq(PLAYER)?
        };
        if !exact_fields(child, &["op", "player", "amount"])?
            || !player_ok
            || !amount.get_type().is(&py.get_type::<PyInt>())
            || !amount.ge(1)?
            || !amount.le(10)?
        {
            return Err(error(
                "An unpaid opponent life-loss payment requires a bounded loss by the payer",
            ));
        }
        return tuple(py, &[string(py, "life.change.effect")]);
    }
    let draw = fields!(py, "op" => "offer_draw", "player" => beneficiary, "drawer" => beneficiary, "count" => 1, "private" => true);
    if equal(child, draw.as_any())?
        && exact_int(&get(child, "count")?, 1)?
        && get(child, "private")?.is(&PyBool::new(py, true))
    {
        return tuple(py, &[string(py, "zone.draw.library_to_hand")]);
    }
    if !get(child, "op")?.eq("create_token")?
        || !get(child, "controller")?.eq(beneficiary)?
        || !get(child, "name")?.eq("Treasure Token")?
        || !exact_int(&get(child, "quantity")?, 1)?
        || !get(child, "tapped")?.is_none()
    {
        return Err(error(
            "An unpaid opponent payment requires the exact optional draw or ordinary Treasure",
        ));
    }
    let token = dict_copy(child)?;
    token.set_item("controller", AWARD)?;
    let kwargs = fields!(py, "effects" => (token,), "target_schema" => py.None(),
        "mechanic_ids" => ("cr-111-tokens",));
    let caps = call(
        py,
        "quorune.rules.token_creation_capability_shapes",
        "fixed_token_creation_node_capabilities",
        (),
        Some(&kwargs),
    )?;
    if !truth(&caps)? {
        return Err(error(
            "An unpaid opponent payment requires the complete typed Treasure definition",
        ));
    }
    Ok(caps)
}

fn read_payment<'py>(
    effect: &Value<'py>,
    payer: &Value<'py>,
    beneficiary: &Value<'py>,
    continued: bool,
) -> PyResult<(Value<'py>, Value<'py>, Value<'py>)> {
    let py = effect.py();
    let mut keys = vec![
        "op",
        "schema_version",
        FIELD,
        "player",
        "beneficiary",
        "cost",
        "payment",
        "effects",
        "declined_effects",
    ];
    if continued {
        keys.extend(["_choice_actor", "_legal_objects", "_stack_label"]);
    }
    let power = marked_power(effect)?;
    let attacker = is_attacker(effect)?;
    let version = if attacker {
        attr(py, ATTACK, "ATTACKER_MANA_PAYMENT_VERSION")?.extract::<i64>()?
    } else if power {
        2
    } else {
        1
    };
    if !map(effect)?
        || !exact_fields(effect, &keys)?
        || !get(effect, "op")?.eq(WRAPPER)?
        || !exact_int(&get(effect, "schema_version")?, 2)?
        || !exact_int(&get(effect, FIELD)?, version)?
        || !get(effect, "beneficiary")?.eq(beneficiary)?
        || !empty(&get(effect, "effects")?)?
    {
        return Err(error(
            "Opponent mana payment has an unsupported result or actor shape",
        ));
    }
    if continued
        && (!get(effect, "_choice_actor")?.eq(payer)?
            || !empty(&get(effect, "_legal_objects")?)?
            || !exact_text(&get(effect, "_stack_label")?)?)
    {
        return Err(error("Opponent mana payment lost its sealed choice state"));
    }
    let cost = effect.get_item("cost")?;
    let generic = if map(&cost)? {
        get(&cost, "GENERIC")?
    } else {
        py.None().into_bound(py)
    };
    if !map(&cost)? || !generic.get_type().is(&py.get_type::<PyInt>()) || generic.lt(0)? {
        return Err(error(
            "Opponent mana payment requires one nonnegative generic price",
        ));
    }
    if !power && (!generic.ge(1)? || !generic.le(10)?) {
        return Err(error(
            "Opponent mana payment requires one positive fixed generic price",
        ));
    }
    let expected = price(&generic)?;
    let cost = dict_copy(&cost)?;
    if !cost.as_any().eq(&expected)?
        || cost
            .values()
            .iter()
            .any(|part| !part.get_type().is(&py.get_type::<PyInt>()))
    {
        return Err(error(
            "Opponent mana payment must use the ordinary generic mana vector",
        ));
    }
    let price_version = if power {
        attr(py, FIXED, "OPPONENT_SOURCE_POWER_MANA_PRICE_VERSION")?
    } else {
        call(py, "builtins", "int", (2,), None)?
    };
    let spec = spec(&expected, &price_version)?;
    let raw = effect.get_item("payment")?;
    if !map(&raw)? || !equal(&raw, &spec.call_method0("to_dict")?)? {
        return Err(error(
            "Opponent mana payment must keep its original typed price",
        ));
    }
    let declined = effect.get_item("declined_effects")?;
    if !sequence(&declined) || declined.len()? != 1 || !map(&declined.get_item(0)?)? {
        return Err(error(
            "Opponent mana payment requires one complete unpaid result",
        ));
    }
    let child = declined.get_item(0)?;
    let recipient = if !payer.is_none() {
        payer.clone()
    } else if attacker {
        attr(py, ATTACK, "ATTACKER_PAYER_REFERENCE")?
    } else {
        string(
            py,
            if payer_event(&child)? == "spell.cast" {
                CASTER
            } else {
                PLAYER
            },
        )
    };
    if !effect.get_item("player")?.eq(recipient)? {
        return Err(error("Opponent mana payment lost its actual payer"));
    }
    let caps = if power {
        if !equal(&child, declined_draw(beneficiary)?.as_any())?
            || !exact_int(&get(&child, "count")?, 1)?
        {
            return Err(error(
                "Declining a source-power price requires the mandatory controller draw",
            ));
        }
        tuple(py, &[string(py, "zone.draw.library_to_hand")])?
    } else if attacker {
        call(
            py,
            ATTACK,
            "attacker_token_capabilities",
            (&child, beneficiary),
            None,
        )?
    } else {
        unpaid(&child, beneficiary, payer, !payer.is_none())?
    };
    Ok((spec, tuple(py, &[frozen(&child)?])?, caps))
}

fn read_template<'py>(effect: &Value<'py>) -> PyResult<Value<'py>> {
    let py = effect.py();
    if marked_power(effect)? {
        return power_capabilities(effect);
    }
    let (spec, _, caps) =
        read_payment(effect, &py.None().into_bound(py), &string(py, AWARD), false)?;
    let mut all = vec![attr(py, OWNER, "OPPONENT_EVENT_MANA_PAYMENT_CAPABILITY")?];
    all.extend(values(&spec.getattr("capabilities")?)?);
    all.extend(values(&caps)?);
    tuple(py, &all)
}

fn supported_program<'py>(program: &Value<'py>, effect: &Value<'py>) -> PyResult<Value<'py>> {
    let py = effect.py();
    let event = program.getattr("event")?;
    let condition = program.getattr("event_condition")?;
    let effects = program.getattr("effects")?;
    let closed = program.getattr("active_zone")?.eq("battlefield")?
        && program.getattr("target_schema")?.is_none()
        && !truth(&program.getattr("handlers")?)?
        && program.getattr("cost_schema")?.is_none()
        && sequence(&effects)
        && effects.len()? == 1
        && effects.get_item(0)?.eq(effect)?;
    if marked_power(effect)? {
        if !closed || !event.eq("spell.cast")? || !equal(&condition, &source_condition(py)?)? {
            return Err(error(
                "A source-power payment needs the original first opposing noncreature cast",
            ));
        }
        return power_capabilities(effect);
    }
    let (_, results, _) =
        read_payment(effect, &py.None().into_bound(py), &string(py, AWARD), false)?;
    let attacker = is_attacker(effect)?;
    let coverage = program.getattr("coverage")?;
    if attacker != event.eq("creature.attacks")?
        || (attacker
            && (!coverage.contains("intervening_condition")?
                || !coverage.contains(attr(py, ATTACK, "DEFENDED_ATTACK_COVERAGE")?)?))
    {
        return Err(error(
            "An attacker payment requires the complete defending condition",
        ));
    }
    if !closed || !matches_condition(&event, &condition, &results.get_item(0)?)? {
        return Err(error(
            "Opponent mana payment needs its original untargeted cast or draw occurrence",
        ));
    }
    read_template(effect)
}

fn resolved<'py>(
    effect: &Value<'py>,
    actor: &Value<'py>,
    beneficiary: &Value<'py>,
    continued: bool,
) -> PyResult<Value<'py>> {
    if !seat(actor)? || !seat(beneficiary)? {
        return Err(error(
            "Opponent mana payment requires two resolved player roles",
        ));
    }
    let (spec, children, _) = read_payment(effect, actor, beneficiary, continued)?;
    tuple(effect.py(), &[spec, children])
}

#[pyclass(module = "_np_rules_native")]
pub struct OpponentEventManaPayment;

#[pymethods]
impl OpponentEventManaPayment {
    #[staticmethod]
    fn marks(effect: &Value<'_>) -> PyResult<bool> {
        Ok(map(effect)? && effect.contains(FIELD)?)
    }

    #[staticmethod]
    fn condition(event: &Value<'_>, condition: &Value<'_>, child: &Value<'_>) -> PyResult<bool> {
        matches_condition(event, condition, child)
    }

    #[staticmethod]
    fn effect<'py>(
        amount: &Value<'py>,
        child: &Value<'py>,
        attacker: bool,
    ) -> PyResult<Value<'py>> {
        payment_template(amount, child, attacker)
    }

    #[staticmethod]
    fn source_power(effect: &Value<'_>) -> PyResult<bool> {
        marked_power(effect)
    }

    #[staticmethod]
    fn power_condition(py: Python<'_>) -> PyResult<Value<'_>> {
        source_condition(py)
    }

    #[staticmethod]
    fn power_effect(py: Python<'_>) -> PyResult<Value<'_>> {
        power_template(py)
    }

    #[staticmethod]
    fn materialize<'py>(
        host: &Value<'py>,
        effect: &Value<'py>,
        item: &Value<'py>,
    ) -> PyResult<Value<'py>> {
        materialize_power(host, effect, item)
    }

    #[staticmethod]
    fn capabilities<'py>(effect: &Value<'py>) -> PyResult<Value<'py>> {
        read_template(effect)
    }

    #[staticmethod]
    fn dependencies<'py>(program: &Value<'py>, effect: &Value<'py>) -> PyResult<Value<'py>> {
        supported_program(program, effect)
    }

    #[staticmethod]
    fn resolved<'py>(
        effect: &Value<'py>,
        actor: &Value<'py>,
        beneficiary: &Value<'py>,
        continued: bool,
    ) -> PyResult<Value<'py>> {
        resolved(effect, actor, beneficiary, continued)
    }

    #[staticmethod]
    fn bind<'py>(item: &Value<'py>, effect: &Value<'py>, resuming: &Value<'py>) -> PyResult<()> {
        let py = item.py();
        call(
            py,
            "quorune.rules.entry_player_counter_payment",
            "bind_entry_player_counter_choice",
            (item, effect),
            Some(&fields!(py, "resuming_actor" => resuming)),
        )?;
        if AffectedSacrificeAlternative::marks(effect)? {
            return AffectedSacrificeAlternative::bind(item, effect, resuming);
        }
        if !Self::marks(effect)? {
            return Ok(());
        }
        let context = item.getattr("context")?;
        let event = get(&context, "event")?;
        let controller = item.getattr("controller")?;
        let ordinary = item.getattr("kind")?.eq("triggered_ability")?;
        if is_attacker(effect)? {
            let payer = get(effect, "player")?;
            let defending = call(
                py,
                ATTACK,
                "defended_attack_recheck",
                (&context, &controller),
                None,
            )?;
            if !ordinary
                || !event.eq("creature.attacks")?
                || !truth(&defending)?
                || (!resuming.is_none() && !resuming.eq(&payer)?)
            {
                return Err(error(
                    "Only the sealed controller of the original attacker may decide whether to pay",
                ));
            }
            resolved(effect, &payer, &controller, !resuming.is_none())?;
            return Ok(());
        }
        let payer = get(
            &context,
            if event.eq("spell.cast")? {
                "controller"
            } else {
                "player"
            },
        )?;
        let decoded = resolved(effect, &payer, &controller, !resuming.is_none())?;
        let child = decoded.get_item(1)?.get_item(0)?;
        let expected_event = if get(&child, "op")?.eq("lose_life")? {
            event.eq("spell.cast")? || event.eq("card.drawn")?
        } else {
            event.eq(payer_event(&child)?)?
        };
        if !ordinary || !expected_event || (!resuming.is_none() && !resuming.eq(&payer)?) {
            return Err(error(
                "Only the original opposing caster or drawer may decide whether to pay",
            ));
        }
        if is_cast_copy(&child)? {
            call(
                py,
                CAST,
                "validate_cast_copy_payment_occurrence",
                (item, child, payer),
                None,
            )?;
        }
        Ok(())
    }
}
