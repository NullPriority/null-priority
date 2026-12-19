use pyo3::exceptions::{PyKeyError, PyTypeError, PyValueError};
use pyo3::prelude::*;
use pyo3::types::{PyDict, PyList, PySet};

use crate::python_affected_sacrifice_alternative::AffectedSacrificeAlternative as Affected;
use crate::python_fixed_effect_payment_spec::{
    decode, integer, invalid, none, rule, spec, text, thaw,
};
use crate::python_scalar_bridge::{
    Value, attr, call, dict_copy, exact_fields, exact_int, fields, get, map, sequence, string,
    truth, tuple, values,
};

const OWNER: &str = "quorune.rules.fixed_effect_payment_shapes";
const FIXED: &str = "quorune.fixed_effect_payment";
const WRAPPER: &str = "offer_optional_mana_payment";
const CONTROLLER: &str = "$controller";
const MECHANIC: &str = "fixed-optional-mana-payment";
const MANDATORY_COUNTER: &str = "mandatory-source-counter-followup";
const COUNTER_UPKEEP: &str = "source-counter-upkeep-draw";
const OPPONENT: &str = "quorune.rules.opponent_event_mana_payment";
const ENTRY: &str = "quorune.rules.entry_player_counter_payment";
const ATTACHED: &str = "quorune.rules.attached_copy_payment";
const SCHEDULED: &str = "quorune.rules.scheduled_life_return";
const LIFE_DECLINE: &str = "quorune.rules.targeted_life_decline";

pub(super) fn decline_branch_is_closed(
    kind: &Value<'_>,
    paid: &Value<'_>,
    declined: &Value<'_>,
    actor: &Value<'_>,
) -> PyResult<bool> {
    if !sequence(paid)
        || paid.len()? != 0
        || !sequence(declined)
        || !(1..=4).contains(&declined.len()?)
    {
        return Ok(false);
    }
    for child in declined.try_iter()? {
        if !map(&child?)? {
            return Ok(false);
        }
    }
    if kind.eq("blight")? {
        return Ok(true);
    }
    if declined.len()? != 1 {
        return Ok(false);
    }

    let child = declined.get_item(0)?;
    if kind.eq("mana")? {
        if get(&child, "op")?.eq("damage")? {
            let amount = get(&child, "amount")?;
            if !integer(&amount) || !amount.gt(0)? || !get(&child, "target")?.eq(actor)? {
                return Ok(false);
            }
            let source = get(&child, "source")?;
            if actor.eq(CONTROLLER)? {
                return Ok(exact_fields(&child, &["op", "source", "target", "amount"])?
                    && source.eq("$source")?);
            }
            // Resolution binds the original damage source, including last known information.
            let snapshot = get(&child, "source_snapshot")?;
            return Ok(exact_fields(
                &child,
                &["op", "source", "target", "amount", "source_snapshot"],
            )? && text(&source)?
                && map(&snapshot)?
                && get(&snapshot, "ref")?.eq(&source)?);
        }
        return get(&child, "op")?.eq("blight");
    }
    if !kind.eq("energy")? || !exact_fields(&child, &["op", "actor", "players", "count"])? {
        return Ok(false);
    }
    let players = child.get_item("players")?;
    Ok(child.get_item("op")?.eq("discard_random_cards")?
        && child.get_item("actor")?.eq(actor)?
        && sequence(&players)
        && players.len()? == 1
        && players.get_item(0)?.eq(actor)?
        && exact_int(&child.get_item("count")?, 1)?)
}

fn normalize_draw_then_energy_decline(text: &str) -> Option<String> {
    let normalized = text
        .split_whitespace()
        .collect::<Vec<_>>()
        .join(" ")
        .to_ascii_lowercase();
    let text = normalized
        .strip_suffix('.')
        .unwrap_or(&normalized)
        .trim_end();
    let (draw, discard) = text.split_once(". then ")?;
    if !draw.starts_with("draw ") {
        return None;
    }
    let (discard, payment) = discard.split_once(" unless you pay ")?;
    if !matches!(
        discard,
        "discard a card at random" | "discard one card at random"
    ) {
        return None;
    }
    let symbols = match payment {
        "{e}{e} (two energy counters)" => "{e}{e}",
        value => value,
    };
    let mut remainder = symbols;
    while let Some(next) = remainder.strip_prefix("{e}") {
        remainder = next;
    }
    if symbols.is_empty() || !remainder.is_empty() {
        return None;
    }
    Some(format!(
        "{draw}. You may pay {}. If you don't, {discard}.",
        symbols.to_ascii_uppercase()
    ))
}

fn failed_shape(error: &PyErr, py: Python<'_>) -> bool {
    error.is_instance_of::<PyValueError>(py)
        || error.is_instance_of::<PyKeyError>(py)
        || error.is_instance_of::<PyTypeError>(py)
}

fn known<'py>(py: Python<'py>, module: &str, name: &str, effect: &Value<'py>) -> PyResult<bool> {
    truth(&call(py, module, name, (effect,), None)?)
}

fn refs(values: &Value<'_>, out: &Bound<'_, PySet>) -> PyResult<()> {
    if map(values)? {
        for value in values.call_method0("values")?.try_iter()? {
            refs(&value?, out)?;
        }
    } else if sequence(values) {
        for value in values.try_iter()? {
            refs(&value?, out)?;
        }
    } else if let Ok(token) = values.extract::<String>() {
        if matches!(
            token.as_str(),
            "$context.player"
                | "$context.target"
                | "$context.defending_player"
                | "$context.previous_controller"
                | "$context.controller"
        ) {
            out.add(token)?;
        }
    }
    Ok(())
}

fn add_caps(out: &Bound<'_, PySet>, caps: &Value<'_>) -> PyResult<()> {
    for cap in caps.try_iter()? {
        out.add(cap?)?;
    }
    Ok(())
}

fn sorted_tuple<'py>(set: &Bound<'py, PySet>) -> PyResult<Value<'py>> {
    tuple(
        set.py(),
        &values(&call(set.py(), "builtins", "sorted", (set,), None)?)?,
    )
}

fn stable<'py>(value: &Value<'py>) -> PyResult<Value<'py>> {
    call(value.py(), "quorune.util", "stable_json", (value,), None)
}

fn result<'py>(
    effects: &Value<'py>,
    target: &Value<'py>,
    mechanic: &Value<'py>,
) -> PyResult<Value<'py>> {
    let py = effects.py();
    let mechanics = PySet::new(py, values(mechanic)?)?;
    mechanics.discard(MECHANIC)?;
    let args = fields!(py,"effects"=>effects,"target_schema"=>target,"mechanic_ids"=>&mechanics);
    let rules = if effects.len()? == 1 {
        let child = effects.get_item(0)?;
        let op = get(&child, "op")?;
        if op.eq("populate")? && child.len()? == 1 && target.is_none() {
            return call(
                py,
                "quorune.rules.token_creation_capability_shapes",
                "fixed_token_creation_node_capabilities",
                (),
                Some(&args),
            );
        }
        if op.eq("double_power_require_block_this_combat")? {
            return call(
                py,
                "quorune.rules.hybrid_combat_payment",
                "child_capabilities",
                (effects, target, &mechanics),
                None,
            );
        }
        let impulse = "quorune.fixed_top_exile";
        if op.eq(attr(py, impulse, "FIXED_TOP_EXILE_OPERATION")?)?
            && get(&child, "scope")?.eq(attr(py, impulse, "CHOSEN_IMPULSE_SCOPE")?)?
        {
            return call(
                py,
                "quorune.rules.discover_capability_shapes",
                "discover_node_capabilities",
                (),
                Some(&args),
            );
        }
        for (module, name) in [
            (
                "quorune.rules.affected_player_discard_capability_shapes",
                "fixed_context_player_discard_node_capabilities",
            ),
            (
                "quorune.rules.event_player_result_shapes",
                "fixed_event_player_result_node_capabilities",
            ),
            (
                "quorune.rules.event_player_choice_shapes",
                "event_player_sacrifice_node_capabilities",
            ),
            (
                "quorune.rules.mill_capability_shapes",
                "fixed_mill_node_capabilities",
            ),
        ] {
            let caps = call(py, module, name, (), Some(&args))?;
            if truth(&caps)? {
                return Ok(caps);
            }
        }
        if op.eq("fixed_library_selection")? {
            return call(
                py,
                "quorune.rules.library_selection_capability_shapes",
                "fixed_library_selection_node_capabilities",
                (),
                Some(&args),
            );
        }
        for (module, name) in [
            (
                "quorune.rules.reanimation_capability_shapes",
                "fixed_target_reanimation_node_capabilities",
            ),
            (
                "quorune.rules.node_capability_shapes",
                "fixed_source_characteristics_node_capabilities",
            ),
        ] {
            let caps = call(py, module, name, (), Some(&args))?;
            if truth(&caps)? {
                return Ok(caps);
            }
        }
        args.del_item("mechanic_ids")?;
        args.set_item("mechanics", mechanics)?;
        return call(
            py,
            "quorune.rules.fixed_effect_clause_shapes",
            "closed_effect_component_capabilities",
            (effects,),
            Some(&{
                args.del_item("effects")?;
                args
            }),
        );
    } else {
        [
            (
                "quorune.rules.fixed_controller_effect_shapes",
                "fixed_controller_effect_sequence_node_capabilities",
            ),
            (
                "quorune.rules.fixed_controller_effect_shapes",
                "fixed_counter_controller_effect_sequence_node_capabilities",
            ),
            (
                "quorune.rules.fixed_effect_clause_shapes",
                "fixed_effect_clause_sequence_node_capabilities",
            ),
            (
                "quorune.rules.target_player_sequences",
                "target_player_sequence_node_capabilities",
            ),
            (
                "quorune.rules.target_set_result_sequences",
                "target_set_result_sequence_capabilities",
            ),
            (
                "quorune.rules.closed_effect_program_shapes",
                "closed_effect_program_node_capabilities",
            ),
            (
                "quorune.rules.node_capability_shapes",
                "fixed_source_effect_sequence_node_capabilities",
            ),
        ]
    };
    for (module, name) in rules {
        let caps = call(py, module, name, (), Some(&args))?;
        if truth(&caps)? {
            return Ok(caps);
        }
    }
    tuple(py, &[])
}

fn mandatory_counter_node<'py>(
    wrapper: &Value<'py>,
    target: &Value<'py>,
    mech: &Value<'py>,
) -> PyResult<Value<'py>> {
    let py = wrapper.py();
    let parts = match call(
        py,
        FIXED,
        "mandatory_source_counter_followup_parts",
        (wrapper,),
        None,
    ) {
        Err(error) if failed_shape(&error, py) => return tuple(py, &[]),
        result => result?,
    };
    let child = parts.get_item(1)?;
    if child.get_item("op")?.eq("damage")? {
        let expected =
            fields!(py,"op"=>"damage","source"=>"$source","target"=>"$target.0","amount"=>1);
        if !stable(&child)?.eq(stable(expected.as_any())?)?
            || !stable(target)?.eq(stable(&attr(
                py,
                OWNER,
                "_MANDATORY_COUNTER_DAMAGE_SCHEMA",
            )?)?)?
        {
            return tuple(py, &[]);
        }
    } else if !target.is_none()
        || !get(&child, "controller")?.eq(CONTROLLER)?
        || !exact_int(&get(&child, "quantity")?, 1)?
        || !map(&get(&child, "characteristics")?)?
        || child.contains("copy_of")?
    {
        return tuple(py, &[]);
    }
    let caps = result(&tuple(py, &[child])?, target, mech)?;
    if !truth(&caps)? {
        return tuple(py, &[]);
    }
    let mut all = values(&parts.get_item(0)?.getattr("capabilities")?)?;
    all.extend(values(&caps)?);
    tuple(py, &all)
}

fn mandatory_counter_runtime<'py>(
    program: &Value<'py>,
    wrapper: &Value<'py>,
) -> PyResult<Value<'py>> {
    let py = program.py();
    let owned = mandatory_counter_node(
        wrapper,
        &program.getattr("target_schema")?,
        &program.getattr("coverage")?,
    )?;
    let effects = program.getattr("effects")?;
    if !truth(&owned)?
        || effects.len()? != 1
        || !effects.get_item(0)?.eq(wrapper)?
        || !program.getattr("active_zone")?.eq("battlefield")?
        || !program.getattr("cost_schema")?.is_none()
        || truth(&program.getattr("handlers")?)?
    {
        return Err(invalid(
            "Mandatory counter payment requires one complete battlefield trigger",
        ));
    }
    let child = wrapper.get_item("effects")?.get_item(0)?;
    let event = program.getattr("event")?;
    let condition = program.getattr("event_condition")?;
    let mut caps = values(&owned)?;
    if child.get_item("op")?.eq("damage")? {
        let subscriptions = "quorune.rules.event_subscriptions";
        let source = fields!(py,"field"=>"card","op"=>"eq","value"=>"$source.ref");
        let terms = tuple(
            py,
            &[
                call(
                    py,
                    subscriptions,
                    "FixedEventSubscription",
                    ("creature.attacks", &source),
                    None,
                )?,
                call(
                    py,
                    subscriptions,
                    "FixedEventSubscription",
                    ("creature.blocks", source),
                    None,
                )?,
            ],
        )?;
        let expected = call(
            py,
            subscriptions,
            "fixed_event_subscription_condition",
            (terms,),
            None,
        )?;
        if !event.eq("creature.attacks")? || !stable(&condition)?.eq(stable(&expected)?)? {
            return Err(invalid(
                "Mandatory counter damage requires its original attack and block subscriptions",
            ));
        }
        caps.extend(
            [
                "trigger.event.normalized_public_action",
                "trigger.subscription.fixed_multi_event",
            ]
            .into_iter()
            .map(|cap| string(py, cap)),
        );
    } else {
        if !event.eq("spell.cast")? || !condition.is_none() {
            return Err(invalid(
                "Mandatory counter token creation requires its original any-player cast event",
            ));
        }
        caps.push(string(py, "trigger.event.normalized_spell_cast"));
    }
    tuple(py, &caps)
}

fn upkeep_condition(py: Python<'_>) -> PyResult<Value<'_>> {
    let owner = "quorune.continuous_conditions";
    let kind =
        attr(py, owner, "FixedPublicStateConditionKind")?.getattr("SOURCE_COUNTER_AT_LEAST")?;
    call(
        py,
        owner,
        "FixedPublicStateConditionSpec",
        (kind,),
        Some(&fields!(py,"amount"=>1,"counter_name"=>"+1/+1")),
    )
}

fn upkeep_dependencies<'py>(program: &Value<'py>) -> PyResult<Value<'py>> {
    let py = program.py();
    let common = "quorune.continuous_conditions";
    let term = fields!(py,"op"=>"truthy","value"=>true,"condition"=>upkeep_condition(py)?.call_method0("to_dict")?);
    term.set_item(
        "field",
        attr(py, common, "FIXED_PUBLIC_STATE_INTERVENING_CONDITION_FIELD")?,
    )?;
    let terms = PyList::new(
        py,
        [
            attr(
                py,
                "quorune.rules.cumulative_object_upkeep",
                "CONTROLLER_UPKEEP",
            )?,
            term.into_any(),
        ],
    )?;
    let schedule = fields!(py,"all"=>terms);
    let payment = spec(
        py,
        "remove_source_counter",
        &fields!(py,"schema_version"=>4,"counter_name"=>"+1/+1","source_ref"=>"$source.zone_object"),
    )?;
    let child = fields!(py,"op"=>"draw","player"=>CONTROLLER,"count"=>1,"private"=>true);
    let effect = fields!(py,"op"=>WRAPPER,"schema_version"=>2,"player"=>CONTROLLER,"payment"=>payment.call_method0("to_dict")?,
        "effects"=>PyList::new(py,[child])?);
    let coverage = program.getattr("coverage")?;
    let target = program.getattr("target_schema")?;
    if !program.getattr("event")?.eq("step.begin")?
        || !program.getattr("active_zone")?.eq("battlefield")?
        || !target.is_none()
        || !program.getattr("cost_schema")?.is_none()
        || truth(&program.getattr("handlers")?)?
        || !coverage.contains("intervening_condition")?
        || !coverage.contains(attr(py, common, "FIXED_PUBLIC_STATE_INTERVENING_COVERAGE")?)?
        || !stable(&program.getattr("event_condition")?)?.eq(stable(schedule.as_any())?)?
        || !stable(&program.getattr("effects")?)?.eq(stable(&tuple(py, &[effect.into_any()])?)?)?
    {
        return Err(invalid(
            "Upkeep counter draw requires the original source threshold, price and private draw",
        ));
    }
    let owned = node(&program.getattr("effects")?, &target, &coverage)?;
    if !truth(&owned)? {
        return Err(invalid(
            "Upkeep counter draw requires the existing fixed-payment owner",
        ));
    }
    let mut caps = values(&owned)?;
    caps.push(string(py, "trigger.condition.fixed_public_state"));
    tuple(py, &caps)
}

fn visit<'py>(
    program: &Value<'py>,
    value: &Value<'py>,
    out: &Bound<'py, PySet>,
    equipped: bool,
) -> PyResult<()> {
    let py = program.py();
    if map(value)? {
        if Affected::marks(value)? {
            return add_caps(out, &Affected::program_required(program, value)?);
        }
        for (owner, mark, read) in [
            (
                "quorune.source_maintenance",
                "uses_entry_permanent_tap_payment",
                "entry_permanent_tap_runtime_dependencies",
            ),
            (
                ATTACHED,
                "uses_attached_copy_payment",
                "attached_copy_payment_program_dependencies",
            ),
        ] {
            if known(py, owner, mark, value)? {
                return add_caps(out, &call(py, owner, read, (program, value), None)?);
            }
        }
        if value.contains("equipped_death_life_draw")? {
            if !equipped {
                return Err(invalid(
                    "Equipped death life draw requires the complete trigger body",
                ));
            }
            return Ok(());
        }
        if known(py, FIXED, "uses_mandatory_source_counter_followup", value)? {
            return add_caps(out, &mandatory_counter_runtime(program, value)?);
        }
        for (owner, mark, read) in [
            (
                "quorune.rules.source_entry_discard_exile",
                "uses_entry_discard_exile",
                "entry_discard_exile_program_dependencies",
            ),
            (
                ENTRY,
                "uses_entry_player_counter_payment",
                "entry_player_counter_payment_dependencies",
            ),
            (
                OPPONENT,
                "uses_opponent_event_mana_payment",
                "opponent_event_mana_payment_program_dependencies",
            ),
            (
                SCHEDULED,
                "is_scheduled_life_return",
                "scheduled_life_return_program_dependencies",
            ),
        ] {
            if known(py, owner, mark, value)? {
                return add_caps(out, &call(py, owner, read, (program, value), None)?);
            }
        }
        if get(value, "op")?.eq(WRAPPER)? && get(value, "schema_version")?.eq(2)? {
            let payment = get(value, "payment")?;
            if !map(&payment)? {
                return Err(invalid("Fixed payment descriptor is unavailable"));
            }
            let occurrences = PySet::empty(py)?;
            refs(&get(value, "effects")?, &occurrences)?;
            refs(&get(value, "declined_effects")?, &occurrences)?;
            let kind = get(&payment, "kind")?;
            if !occurrences.is_empty()
                || known(py, LIFE_DECLINE, "is_targeted_life_decline_effect", value)?
                || kind.eq("source_sacrifice")?
                || kind.eq("return_owner_hand")?
                || kind.eq(attr(
                    py,
                    "quorune.rules.hybrid_resolution_payment",
                    "HYBRID_RESOLUTION_PAYMENT_KIND",
                )?)?
            {
                let caps = node(
                    &tuple(py, &[value.clone()])?,
                    &program.getattr("target_schema")?,
                    &program.getattr("coverage")?,
                )?;
                let fail =
                    || invalid("Fixed payment result lacks its closed occurrence-player scope");
                if !truth(&caps)? {
                    return Err(fail());
                }
                for seat in occurrences.iter() {
                    if !truth(&call(
                        py,
                        "quorune.rules.event_player_result_shapes",
                        "_event_player_reference_is_closed",
                        (program, seat),
                        None,
                    )?)? {
                        return Err(fail());
                    }
                }
                add_caps(out, &caps)?;
            }
        }
        for child in value.call_method0("values")?.try_iter()? {
            visit(program, &child?, out, equipped)?;
        }
    } else if sequence(value) {
        for child in value.try_iter()? {
            visit(program, &child?, out, equipped)?;
        }
    }
    Ok(())
}

fn runtime<'py>(program: &Value<'py>) -> PyResult<Value<'py>> {
    let py = program.py();
    let coverage = call(
        py,
        "builtins",
        "getattr",
        (program, "coverage", tuple(py, &[])?),
        None,
    )?;
    if coverage.contains(COUNTER_UPKEEP)? {
        return upkeep_dependencies(program);
    }
    let effects = program.getattr("effects")?;
    if coverage.contains(MANDATORY_COUNTER)?
        && (effects.len()? != 1
            || !known(
                py,
                FIXED,
                "uses_mandatory_source_counter_followup",
                &effects.get_item(0)?,
            )?)
    {
        return Err(invalid(
            "Mandatory counter follow-up requires its explicit payment version",
        ));
    }
    let caps = PySet::empty(py)?;
    for (module, name) in [
        (
            "quorune.rules.life_gain_counted_results",
            "life_gain_counter_payment_program_dependencies",
        ),
        (
            "quorune.rules.entrant_x_reflexive",
            "entrant_x_payment_program_dependencies",
        ),
        (
            "quorune.rules.mandatory_sacrifice_reanimation",
            "mandatory_sacrifice_reanimation_runtime_dependencies",
        ),
        (
            "quorune.rules.life_gain_counted_results",
            "capped_life_gain_draw_program_dependencies",
        ),
        (
            "quorune.rules.life_gain_counted_results",
            "life_gain_life_draw_program_dependencies",
        ),
        (
            "quorune.spell_caster_sacrifice_payment",
            "spell_caster_sacrifice_payment_program_dependencies",
        ),
        (
            "quorune.rules.optional_sacrifice_stats",
            "optional_sacrifice_stat_program_dependencies",
        ),
        (
            "quorune.rules.fractional_life_payment",
            "fractional_life_payment_program_dependencies",
        ),
    ] {
        add_caps(&caps, &call(py, module, name, (program,), None)?)?;
    }
    let equipped = call(
        py,
        FIXED,
        "equipped_death_life_draw_program_dependencies",
        (program,),
        None,
    )?;
    add_caps(&caps, &equipped)?;
    visit(program, &effects, &caps, truth(&equipped)?)?;
    sorted_tuple(&caps)
}

fn node<'py>(
    effects: &Value<'py>,
    target: &Value<'py>,
    mechanics: &Value<'py>,
) -> PyResult<Value<'py>> {
    let py = effects.py();
    let empty = || tuple(py, &[]);
    let guarded = |result: PyResult<Value<'py>>| match result {
        Err(error) if failed_shape(&error, py) => empty(),
        value => value,
    };
    let mech = PySet::new(py, values(mechanics)?)?;
    if !mech.contains(MECHANIC)? || effects.len()? != 1 {
        return empty();
    }
    let wrapper = effects.get_item(0)?;
    if Affected::marks(&wrapper)? {
        return guarded(Affected::node_required(&wrapper, target, mech.as_any()));
    }
    for (owner, mark, read) in [
        (
            ATTACHED,
            "uses_attached_copy_payment",
            "attached_copy_payment_capabilities",
        ),
        (
            "quorune.rules.source_entry_discard_exile",
            "uses_entry_discard_exile",
            "entry_discard_exile_capabilities",
        ),
        (
            OPPONENT,
            "uses_opponent_event_mana_payment",
            "opponent_event_mana_payment_capabilities",
        ),
    ] {
        if known(py, owner, mark, &wrapper)? {
            return if target.is_none() {
                guarded(call(py, owner, read, (&wrapper,), None))
            } else {
                empty()
            };
        }
    }
    if wrapper.contains("equipped_death_life_draw")? {
        return if target.is_none() {
            guarded(call(
                py,
                FIXED,
                "equipped_death_life_draw_dependencies",
                (&wrapper,),
                None,
            ))
        } else {
            empty()
        };
    }
    if known(
        py,
        FIXED,
        "uses_mandatory_source_counter_followup",
        &wrapper,
    )? {
        return mandatory_counter_node(&wrapper, target, mech.as_any());
    }
    let mandatory_reanim = "quorune.rules.mandatory_sacrifice_reanimation";
    if known(
        py,
        mandatory_reanim,
        "uses_mandatory_sacrifice_reanimation",
        &wrapper,
    )? {
        return guarded(call(
            py,
            mandatory_reanim,
            "mandatory_sacrifice_reanimation_node_dependencies",
            (&wrapper, target),
            None,
        ));
    }
    if known(py, ENTRY, "uses_entry_player_counter_payment", &wrapper)? {
        if !target.is_none()
            || !mech.contains(attr(py, ENTRY, "ENTRY_PLAYER_COUNTER_PAYMENT_MECHANIC")?)?
            || !known(py, ENTRY, "is_entry_player_counter_payment", &wrapper)?
        {
            return empty();
        }
        return call(
            py,
            ENTRY,
            "entry_player_counter_payment_capabilities",
            (),
            None,
        );
    }
    for (owner, mark, read) in [
        (
            SCHEDULED,
            "is_scheduled_life_return",
            "scheduled_life_return_node_dependencies",
        ),
        (
            LIFE_DECLINE,
            "is_targeted_life_decline_effect",
            "targeted_life_decline_node_capabilities",
        ),
    ] {
        if known(py, owner, mark, &wrapper)? {
            return call(py, owner, read, (&wrapper, target, &mech), None);
        }
    }
    let cast = "quorune.spell_caster_sacrifice_payment";
    if known(py, cast, "uses_spell_caster_sacrifice_payment", &wrapper)? {
        return if target.is_none() {
            guarded(call(
                py,
                cast,
                "spell_caster_sacrifice_payment_capabilities",
                (&wrapper,),
                None,
            ))
        } else {
            empty()
        };
    }
    if !map(&wrapper)? {
        return empty();
    }
    let version = get(&wrapper, "schema_version")?;
    for (v, module, class, factory, capability) in [
        (
            11,
            "quorune.cumulative_graveyard_upkeep",
            "GraveyardLibraryCostSpec",
            "from_effect",
            true,
        ),
        (
            10,
            "quorune.cumulative_effect_cost_upkeep",
            "UpkeepEffectCostSpec",
            "from_effect",
            true,
        ),
        (
            9,
            "quorune.cumulative_alternative_mana_upkeep",
            "CumulativeAlternativeManaSpec",
            "from_effect",
            true,
        ),
        (
            8,
            "quorune.cumulative_counter_upkeep",
            "CumulativeCounterUpkeepSpec",
            "from_effect",
            true,
        ),
        (
            7,
            "quorune.cumulative_object_upkeep",
            "CumulativeObjectUpkeepSpec",
            "from_effect",
            true,
        ),
        (
            6,
            "quorune.cast_source_sacrifice_payment",
            "",
            "cast_source_sacrifice_spec",
            true,
        ),
    ] {
        if version.eq(v)? {
            if !target.is_none() {
                return empty();
            }
            let found = if class.is_empty() {
                call(py, module, factory, (&wrapper,), None)
            } else {
                attr(py, module, class)?.call_method1(factory, (&wrapper,))
            };
            return guarded(found.and_then(|s| {
                if capability {
                    s.getattr("capabilities")
                } else {
                    Ok(s)
                }
            }));
        }
    }
    if version.eq(4)? {
        let args = fields!(py,"effects"=>effects,"target_schema"=>target,"mechanic_ids"=>&mech);
        return call(
            py,
            "quorune.rules.reflexive_payment_shapes",
            "reflexive_payment_node_capabilities",
            (),
            Some(&args),
        );
    }
    if version.eq(3)? {
        let args = fields!(py,"target_schema"=>target,"mechanic_ids"=>&mech);
        return call(
            py,
            "quorune.source_maintenance",
            "source_maintenance_node_capabilities",
            (&wrapper,),
            Some(&args),
        );
    }
    let mut keys = vec!["op", "schema_version", "player", "payment", "effects"];
    let decline = wrapper.contains("declined_effects")?;
    let price = wrapper.contains("cost")?;
    if decline {
        keys.push("declined_effects");
    }
    if price {
        keys.push("cost");
    }
    if !exact_fields(&wrapper, &keys)?
        || !get(&wrapper, "op")?.eq(WRAPPER)?
        || !exact_int(&version, 2)?
        || !get(&wrapper, "player")?.eq(CONTROLLER)?
    {
        return empty();
    }
    let payment = match decode(&wrapper.get_item("payment")?, true) {
        Err(error) if failed_shape(&error, py) => return empty(),
        value => value?,
    };
    let pv = payment.getattr("schema_version")?;
    if pv.eq(14)? {
        return empty();
    }
    if pv.eq(16)? {
        if !target.is_none() {
            return empty();
        }
        if let Err(error) = call(
            py,
            FIXED,
            "mandatory_artifact_sacrifice_result_parts",
            (&wrapper,),
            None,
        ) {
            return if failed_shape(&error, py) {
                empty()
            } else {
                Err(error)
            };
        }
    }
    let kind = payment.getattr("kind")?;
    let kind_value: String = kind.extract()?;
    let mana = kind_value == "mana";
    if price != mana
        || mana
            && !dict_copy(&wrapper.get_item("cost")?)?
                .as_any()
                .eq(payment.getattr("requirements")?)?
    {
        return empty();
    }
    let predicate = payment.getattr("predicate")?;
    if matches!(kind_value.as_str(), "discard" | "exile" | "mana_discard")
        && !predicate.getattr("owner")?.eq(CONTROLLER)?
    {
        return empty();
    }
    if matches!(
        kind_value.as_str(),
        "sacrifice" | "tap" | "blight" | "return_owner_hand"
    ) && !predicate.getattr("controller")?.eq(CONTROLLER)?
    {
        return empty();
    }
    let source = "$source.zone_object";
    if kind_value == "sacrifice" && pv.eq(6)? && !predicate.getattr("exclude_ref")?.eq(source)? {
        return empty();
    }
    if matches!(
        kind_value.as_str(),
        "remove_source_counter" | "source_sacrifice"
    ) && !payment.getattr("source_ref")?.eq(source)?
    {
        return empty();
    }
    let mut nested = wrapper.get_item("effects")?;
    if decline {
        let alternative = wrapper.get_item("declined_effects")?;
        if !target.is_none()
            || !decline_branch_is_closed(&kind, &nested, &alternative, &get(&wrapper, "player")?)?
        {
            return empty();
        }
        nested = alternative;
    }
    if !sequence(&nested) || !(1..=4).contains(&nested.len()?) {
        return empty();
    }
    for effect in nested.try_iter()? {
        let effect = effect?;
        if !map(&effect)?
            || get(&effect, "op")?.eq(WRAPPER)?
            || get(&effect, "op")?.eq("offer_optional_effect")?
            || kind_value == "return_owner_hand" && get(&effect, "card")?.eq("$source")?
        {
            return empty();
        }
    }
    let selected = result(&nested, target, mech.as_any())?;
    if !truth(&selected)? {
        return empty();
    }
    let caps = PySet::new(py, values(&payment.getattr("capabilities")?)?)?;
    add_caps(&caps, &selected)?;
    sorted_tuple(&caps)
}

#[pyclass(module = "_quorune_rules_native")]
pub struct FixedPaymentShapes;
#[pymethods]
impl FixedPaymentShapes {
    #[staticmethod]
    fn controlled_token_quantity(wrapper: &Value<'_>) -> PyResult<bool> {
        if !exact_fields(wrapper, &["op", "player", "cost", "effects"])?
            || !get(wrapper, "op")?.eq(WRAPPER)?
            || !get(wrapper, "player")?.eq(CONTROLLER)?
        {
            return Ok(false);
        }
        let children = get(wrapper, "effects")?;
        if !sequence(&children) || children.len()? != 1 {
            return Ok(false);
        }
        let token = children.get_item(0)?;
        if !exact_fields(
            &token,
            &["op", "name", "controller", "quantity", "characteristics"],
        )? || !get(&token, "op")?.eq("create_token")?
            || !get(&token, "controller")?.eq(CONTROLLER)?
        {
            return Ok(false);
        }
        let amount = get(&token, "quantity")?;
        if !map(&amount)?
            || !get(&amount, "kind")?.eq("public_query_effect_amount")?
            || !exact_int(&get(&amount, "schema_version")?, 1)?
            || !exact_int(&get(&amount, "coefficient")?, 1)?
        {
            return Ok(false);
        }
        let quantity = get(&amount, "quantity")?;
        if !map(&quantity)?
            || !get(&quantity, "scope")?.eq("controller_zone")?
            || !exact_int(&get(&quantity, "schema_version")?, 1)?
        {
            return Ok(false);
        }
        let query = get(&quantity, "query")?;
        Ok(map(&query)?
            && thaw(&get(&query, "zones")?)?.eq(PyList::new(wrapper.py(), ["battlefield"])?)?)
    }

    #[staticmethod]
    fn source_damage_unless_paid(event: &str, variant: &str, body: &str) -> Option<String> {
        let prefix = match (event, variant) {
            ("step.begin", "your upkeep") => "this creature deals ",
            ("creature.attacks", "source_attacks") => "it deals ",
            _ => return None,
        };
        let text = body.to_ascii_lowercase();
        let (amount, cost) = text
            .strip_prefix(prefix)?
            .strip_suffix('.')?
            .split_once(" damage to you unless you pay ")?;
        if amount.starts_with('0')
            || amount.is_empty()
            || !amount.bytes().all(|c| c.is_ascii_digit())
            || !cost.starts_with('{')
            || !cost.ends_with('}')
            || !cost
                .bytes()
                .all(|c| "{}wubrgc0123456789".as_bytes().contains(&c))
        {
            return None;
        }
        Some(format!(
            "You may pay {}. If you don't, this creature deals {amount} damage to you.",
            cost.to_ascii_uppercase()
        ))
    }
    /// A missing mana value denotes the positive, player-selected reflexive cost.
    /// Zero is payable only for the alternative casting cost.
    #[staticmethod]
    fn resolved_energy_cost(
        available: &Value<'_>,
        selected: &Value<'_>,
        mana_value: &Value<'_>,
    ) -> PyResult<bool> {
        if !integer(available) || !integer(selected) || selected.lt(0)? || selected.gt(available)? {
            return Ok(false);
        }
        if mana_value.is_none() {
            return selected.gt(0);
        }
        Ok(integer(mana_value) && selected.eq(mana_value)?)
    }

    #[staticmethod]
    fn normalize_draw_then_energy_decline(text: &str) -> Option<String> {
        normalize_draw_then_energy_decline(text)
    }
    #[staticmethod]
    fn decline_branch_is_closed(
        kind: &Value<'_>,
        paid: &Value<'_>,
        declined: &Value<'_>,
    ) -> PyResult<bool> {
        let actor = pyo3::types::PyString::new(kind.py(), CONTROLLER);
        decline_branch_is_closed(kind, paid, declined, actor.as_any())
    }
    #[staticmethod]
    fn result<'py>(
        effects: &Value<'py>,
        target: &Value<'py>,
        mechanics: &Value<'py>,
    ) -> PyResult<Value<'py>> {
        result(effects, target, mechanics)
    }
    #[staticmethod]
    fn node<'py>(
        effects: &Value<'py>,
        target: &Value<'py>,
        mechanics: &Value<'py>,
    ) -> PyResult<Value<'py>> {
        node(effects, target, mechanics)
    }
    #[staticmethod]
    fn runtime<'py>(program: &Value<'py>) -> PyResult<Value<'py>> {
        runtime(program)
    }
    #[staticmethod]
    fn source_counter_upkeep(py: Python<'_>) -> PyResult<Value<'_>> {
        upkeep_condition(py)
    }
}
