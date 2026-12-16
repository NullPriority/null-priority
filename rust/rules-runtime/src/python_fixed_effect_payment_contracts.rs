//! Authenticated fixed-payment result recipes and runtime capability routing.

use pyo3::prelude::*;
use pyo3::types::{PyBool, PyDict, PyList};

use crate::python_affected_sacrifice_alternative::AffectedSacrificeAlternative as Affected;
use crate::python_fixed_effect_payment_spec::{
    decode, frozen, integer, invalid, rule, spec, text, thaw,
};
use crate::python_scalar_bridge::{
    Value, attr, call, exact_fields, exact_int, fields, get, map, sequence, string, truth, tuple,
    values,
};

const WRAPPER: &str = "offer_optional_mana_payment";
const OWNER: &str = "quorune.fixed_effect_payment";
const EQUIPPED: &str = "equipped_death_life_draw";
const CONTROLLER: &str = "$controller";
const CAST_OPPONENT: &str = "quorune.rules.opponent_event_mana_payment";
const ATTACHED: &str = "quorune.rules.attached_copy_payment";
const ENTRY: &str = "quorune.rules.entry_player_counter_payment";
const MAINTENANCE: &str = "quorune.source_maintenance";

fn equipped_template(py: Python<'_>) -> PyResult<Value<'_>> {
    let effect = fields!(py, "op" => WRAPPER, "schema_version" => 2, "player" => CONTROLLER);
    effect.set_item(EQUIPPED, 1)?;
    Ok(effect.into_any())
}

fn equipped_dependencies<'py>(effect: &Value<'py>) -> PyResult<Value<'py>> {
    let py = effect.py();
    if !map(effect)? || !effect.contains(EQUIPPED)? {
        return tuple(py, &[]);
    }
    if !integer(&get(effect, "schema_version")?)
        || !integer(&effect.get_item(EQUIPPED)?)
        || !thaw(effect)?.eq(equipped_template(py)?)?
    {
        return Err(invalid(
            "Equipped death life draw requires the exact controller payment and same-size draw",
        ));
    }
    rule(py, "_EQUIPPED_DEATH_LIFE_DRAW_DEPENDENCIES")
}

fn equipped_program<'py>(program: &Value<'py>) -> PyResult<Value<'py>> {
    let py = program.py();
    let effects = program.getattr("effects")?;
    let mut marked = Vec::new();
    for effect in effects.try_iter()? {
        let effect = effect?;
        if effect.contains(EQUIPPED)? {
            marked.push(effect);
        }
    }
    if marked.is_empty() {
        return tuple(py, &[]);
    }
    if effects.len()? != 1
        || !program.getattr("target_schema")?.is_none()
        || !program.getattr("cost_schema")?.is_none()
        || truth(&program.getattr("handlers")?)?
        || !program.getattr("active_zone")?.eq("battlefield")?
        || !program.getattr("event")?.eq("creature.dies")?
        || !thaw(&program.getattr("event_condition")?)?.eq(rule(py, "_EQUIPPED_CREATURE_DEATH")?)?
    {
        return Err(invalid(
            "Equipped death life draw must use the original creature death and attachment occurrence",
        ));
    }
    equipped_dependencies(&marked[0])
}

fn bind_equipped<'py>(item: &Value<'py>, raw: &Value<'py>) -> PyResult<Value<'py>> {
    let py = item.py();
    equipped_dependencies(raw)?;
    let ctx = item.getattr("context")?;
    let power = get(&ctx, "power")?;
    if !get(&ctx, "event")?.eq("creature.dies")?
        || !integer(&power)
        || !truth(&get(&ctx, "card_object_identity")?)?
        || !truth(&get(&ctx, "attachments")?)?
    {
        return Err(invalid(
            "The normalized equipped-creature death is missing its recorded last power",
        ));
    }
    let amount = call(py, "builtins", "max", (0, power), None)?;
    let cost = spec(
        py,
        "life",
        &fields!(py, "amount" => &amount, "schema_version" => 14),
    )?;
    let player = item.getattr("controller")?;
    let children = PyList::empty(py);
    if truth(&amount)? {
        children.append(
            fields!(py, "op" => "draw", "player" => &player, "count" => amount, "private" => true),
        )?;
    }
    Ok(
        fields!(py, "op" => WRAPPER, "schema_version" => 2, "player" => player,
        "payment" => cost.call_method0("to_dict")?, "effects" => children)
        .into_any(),
    )
}

fn marks_counter(value: &Value<'_>) -> PyResult<bool> {
    Ok(map(value)? && get(value, "op")?.eq(WRAPPER)? && get(value, "schema_version")?.eq(16)?)
}

fn valid_player(effect: &Value<'_>, version: i64, resolved: bool) -> PyResult<bool> {
    let player = get(effect, "player")?;
    Ok(exact_int(&get(effect, "schema_version")?, version)?
        && text(&player)?
        && (resolved || player.eq(CONTROLLER)?))
}

fn one_result<'py>(value: &Value<'py>, diagnostic: &str) -> PyResult<Value<'py>> {
    let effects = value.get_item("effects")?;
    if !sequence(&effects) || effects.len()? != 1 || !map(&effects.get_item(0)?)? {
        return Err(invalid(diagnostic));
    }
    effects.get_item(0)
}

fn counter_parts<'py>(value: &Value<'py>, resolved: bool) -> PyResult<Value<'py>> {
    if !marks_counter(value)?
        || !exact_fields(
            value,
            &["op", "schema_version", "player", "payment", "effects"],
        )?
        || !valid_player(value, 16, resolved)?
    {
        return Err(invalid(
            "Mandatory counter payment requires its closed resolution wrapper",
        ));
    }
    let spec = decode(&value.get_item("payment")?, false)?;
    if !spec.getattr("kind")?.eq("remove_source_counter")?
        || !spec.getattr("counter_name")?.eq("+1/+1")?
        || !spec.getattr("amount")?.eq(1)?
    {
        return Err(invalid(
            "Mandatory counter payment requires one +1/+1 counter from the source",
        ));
    }
    if !resolved && !spec.getattr("source_ref")?.eq("$source.zone_object")? {
        return Err(invalid(
            "Mandatory counter payment requires the original source incarnation",
        ));
    }
    let message = "Mandatory counter payment requires its fixed damage or token result";
    let result = one_result(value, message)?;
    if !get(&result, "op")?.eq("damage")? && !get(&result, "op")?.eq("create_token")? {
        return Err(invalid(message));
    }
    tuple(value.py(), &[spec, result])
}

fn artifact_parts<'py>(value: &Value<'py>, resolved: bool) -> PyResult<Value<'py>> {
    let py = value.py();
    if !exact_fields(
        value,
        &["op", "schema_version", "player", "payment", "effects"],
    )? || !get(value, "op")?.eq(WRAPPER)?
        || !valid_player(value, 2, resolved)?
    {
        return Err(invalid(
            "Mandatory artifact sacrifice requires the fixed controller result",
        ));
    }
    let payment = decode(&value.get_item("payment")?, true)?;
    if !payment.getattr("schema_version")?.eq(16)?
        || !payment
            .getattr("predicate")?
            .getattr("controller")?
            .eq(value.get_item("player")?)?
    {
        return Err(invalid(
            "Mandatory artifact sacrifice requires its current controller",
        ));
    }
    let child = one_result(
        value,
        "Mandatory artifact sacrifice requires its single source counter result",
    )?;
    let expected = fields!(py,"op"=>"place_counters","card"=>"$source.zone_object","counter"=>"+1/+1","amount"=>2,"source"=>"$source");
    if resolved && exact_fields(&child, &["op", "card", "counter", "amount", "source"])? {
        for field in ["card", "source"] {
            let bound = child.get_item(field)?;
            if !bound.is_none()
                && (!text(&bound)? || truth(&bound.call_method1("startswith", ("$",))?)?)
            {
                return Err(invalid(
                    "Artifact sacrifice result lost its bound counter recipient",
                ));
            }
            expected.set_item(field, bound)?;
        }
    }
    if !integer(&get(&child, "amount")?) || !frozen(&child)?.eq(frozen(expected.as_any())?)? {
        return Err(invalid(
            "Mandatory artifact sacrifice requires two counters on the original source",
        ));
    }
    tuple(py, &[payment, child])
}

fn requires_maintenance<'py>(effect: &Value<'py>, failure: &str) -> PyResult<Value<'py>> {
    let py = effect.py();
    let opts = fields!(py,"target_schema"=>py.None(),"mechanic_ids"=>(attr(py,MAINTENANCE,"SOURCE_MAINTENANCE_MECHANIC")?,));
    let deps = call(
        py,
        MAINTENANCE,
        "source_maintenance_node_capabilities",
        (effect,),
        Some(&opts),
    )?;
    if !truth(&deps)? {
        return Err(invalid(failure));
    }
    Ok(deps)
}

fn published_caps<'py>(effect: &Value<'py>) -> PyResult<Value<'py>> {
    let py = effect.py();
    if !map(effect)? || !get(effect, "op")?.eq(WRAPPER)? {
        return tuple(py, &[]);
    }
    if Affected::marks(effect)? {
        return Affected::required(effect);
    }
    for (owner, mark, required) in [
        (
            ATTACHED,
            "uses_attached_copy_payment",
            "attached_copy_payment_capabilities",
        ),
        (
            CAST_OPPONENT,
            "uses_opponent_event_mana_payment",
            "opponent_event_mana_payment_capabilities",
        ),
    ] {
        if truth(&call(py, owner, mark, (effect,), None)?)? {
            return call(py, owner, required, (effect,), None);
        }
    }
    let equipped = equipped_dependencies(effect)?;
    if truth(&equipped)? {
        return Ok(equipped);
    }
    if marks_counter(effect)? {
        return counter_parts(effect, false)?
            .get_item(0)?
            .getattr("capabilities");
    }
    let wrapper_version = get(effect, "schema_version")?;
    if wrapper_version.eq(13)? {
        let opts = fields!(py,"effects"=>(effect,),"target_schema"=>py.None());
        let result = call(
            py,
            "quorune.rules.optional_sacrifice_stats",
            "optional_sacrifice_stat_node_capabilities",
            (),
            Some(&opts),
        )?;
        if !truth(&result)? {
            return Err(invalid(
                "Resolution sacrifice stats require their complete price and result",
            ));
        }
        return Ok(result);
    }
    if wrapper_version.eq(12)? {
        return call(
            py,
            "quorune.rules.recover",
            "recover_node_dependencies",
            (effect,),
            None,
        );
    }
    for (owner, mark, required) in [
        (
            "quorune.rules.scheduled_life_return",
            "is_scheduled_life_return",
            "scheduled_life_return_payload_dependencies",
        ),
        (
            "quorune.rules.targeted_life_decline",
            "is_targeted_life_decline_effect",
            "targeted_life_decline_payload_dependencies",
        ),
    ] {
        if truth(&call(py, owner, mark, (effect,), None)?)? {
            return call(py, owner, required, (effect,), None);
        }
    }
    let desc = get(effect, "payment")?;
    if !map(&desc)? {
        return tuple(py, &[]);
    }
    let v = get(&desc, "schema_version")?;
    if v.eq(20)? {
        return requires_maintenance(
            effect,
            "The entry tap payment requires its exact source maintenance effect",
        );
    }
    if v.eq(14)? {
        return Err(invalid(
            "An equipped-death life quote may only be generated at resolution",
        ));
    }
    if truth(&call(
        py,
        ENTRY,
        "uses_entry_player_counter_payment",
        (effect,),
        None,
    )?)? {
        if !truth(&call(
            py,
            ENTRY,
            "is_entry_player_counter_payment",
            (effect,),
            None,
        )?)? {
            return Err(invalid(
                "Land entry counter payment requires its fixed scoped descriptor",
            ));
        }
        return call(
            py,
            ENTRY,
            "entry_player_counter_payment_capabilities",
            (),
            None,
        );
    }
    let kind = get(&desc, "kind")?;
    if kind.eq("blight")? {
        let cost = decode(&desc, false)?;
        if !integer(&wrapper_version)
            || !(wrapper_version.eq(2)? || wrapper_version.eq(4)?)
            || !get(effect, "player")?.eq(CONTROLLER)?
            || !cost
                .getattr("predicate")?
                .getattr("controller")?
                .eq(CONTROLLER)?
        {
            return Err(invalid(
                "Blight payment requires its closed controller resolution scope",
            ));
        }
        return cost.getattr("capabilities");
    }
    let hybrid = attr(
        py,
        "quorune.rules.hybrid_resolution_payment",
        "HYBRID_RESOLUTION_PAYMENT_KIND",
    )?;
    if kind.eq(hybrid)? {
        if !exact_int(&wrapper_version, 2)? || effect.contains("cost")? {
            return Err(invalid(
                "Hybrid prices require their version-two optional payment wrapper",
            ));
        }
        return decode(&desc, false)?.getattr("capabilities");
    }
    if kind.eq("return_owner_hand")? {
        let cost = decode(&desc, false)?;
        if !exact_int(&wrapper_version, 2)?
            || !get(effect, "player")?.eq(CONTROLLER)?
            || !cost
                .getattr("predicate")?
                .getattr("controller")?
                .eq(CONTROLLER)?
            || effect.contains("cost")?
            || effect.contains("declined_effects")?
        {
            return Err(invalid(
                "Return payment requires its closed controller resolution scope",
            ));
        }
        return cost.getattr("capabilities");
    }
    if v.eq(19)? {
        return requires_maintenance(
            effect,
            "Mandatory creature sacrifice requires its exact source maintenance effect",
        );
    }
    if v.eq(16)? {
        let mut caps = values(
            &artifact_parts(effect, false)?
                .get_item(0)?
                .getattr("capabilities")?,
        )?;
        caps.push(string(py, "counter.producer.fixed_effect"));
        return tuple(py, &caps);
    }
    if rule(py, "MANDATORY_REANIMATION_PAYMENT_VERSIONS")?.contains(&v)? {
        return call(
            py,
            "quorune.rules.mandatory_sacrifice_reanimation",
            "mandatory_sacrifice_reanimation_payload_dependencies",
            (effect,),
            None,
        );
    }
    if v.eq(22)? {
        let price = decode(&desc, true)?;
        if !exact_int(&wrapper_version, 2)?
            || !price
                .getattr("predicate")?
                .getattr("controller")?
                .eq(get(effect, "player")?)?
        {
            return Err(invalid(
                "Mandatory creature sacrifice requires the resolving controller",
            ));
        }
        return price.getattr("capabilities");
    }
    let mandatory = v.eq(8)?;
    if !mandatory && !kind.eq("mana_discard")? {
        return tuple(py, &[]);
    }
    if mandatory && !exact_int(&wrapper_version, 2)? {
        return Err(invalid(
            "Mandatory discard requires a fixed resolution payment",
        ));
    }
    let cost = decode(&desc, mandatory)?;
    if !cost
        .getattr("predicate")?
        .getattr("owner")?
        .eq(get(effect, "player")?)?
    {
        return Err(invalid(if mandatory {
            "Mandatory discard requires its own payer hand"
        } else {
            "Combined payment requires its own payer hand"
        }));
    }
    cost.getattr("capabilities")
}

#[pyclass(module = "_quorune_rules_native")]
pub struct FixedEffectPaymentContracts;

#[pymethods]
impl FixedEffectPaymentContracts {
    #[staticmethod]
    fn equipped_effect(py: Python<'_>) -> PyResult<Value<'_>> {
        equipped_template(py)
    }
    #[staticmethod]
    fn equipped_dependencies<'py>(effect: &Value<'py>) -> PyResult<Value<'py>> {
        equipped_dependencies(effect)
    }
    #[staticmethod]
    fn equipped_program<'py>(program: &Value<'py>) -> PyResult<Value<'py>> {
        equipped_program(program)
    }
    #[staticmethod]
    fn bind_equipped<'py>(item: &Value<'py>, raw: &Value<'py>) -> PyResult<Value<'py>> {
        bind_equipped(item, raw)
    }
    #[staticmethod]
    fn marks_counter(value: &Value<'_>) -> PyResult<bool> {
        marks_counter(value)
    }
    #[staticmethod]
    fn counter_parts<'py>(value: &Value<'py>, resolved: bool) -> PyResult<Value<'py>> {
        counter_parts(value, resolved)
    }
    #[staticmethod]
    fn artifact_parts<'py>(value: &Value<'py>, resolved: bool) -> PyResult<Value<'py>> {
        artifact_parts(value, resolved)
    }
    #[staticmethod]
    fn payload_dependencies<'py>(effect: &Value<'py>) -> PyResult<Value<'py>> {
        published_caps(effect)
    }
}
