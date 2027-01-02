//! Targeting a player in the same committed occurrence that supplied a source amount.

use np_python_bridge::python_scalar_bridge::{
    Value, attr, call, dict_copy, exact_fields, exact_int, fields, get, map, string, truth, tuple,
    values,
};
use pyo3::exceptions::{PyTypeError, PyValueError};
use pyo3::prelude::*;
use pyo3::types::{PyBool, PyDict, PyInt, PyList, PyString};

const OWNER: &str = "quorune.rules.event_player_targets";
const COMPILER: &str = "quorune.compiler.event_player_target_results";
const DAMAGE_GRAVE: &str = "quorune.rules.targeted_graveyard_outcomes";
const IMM: &str = "quorune.replacement.immutable";
const TARGET_DAMAGE: &str = "quorune.rules.damage_capability_shapes";
const CAPABILITY: &str = "target.player.other_than_original_spell_caster";
const MECHANIC: &str = "cast-other-player-mana-value-damage";
const EXCLUDED: &str = "excluded_player_seat";
const ROLE: &str = "$context.original_spell_caster";
const DAMAGE_RETURN: &str = "zone.reanimate.damaged_player_graveyard_target";
const DAMAGE_RETURN_TEMPLATE: &str = "damaged-player-optional-graveyard-return-v1";
const OPTIONAL: &str = "fixed-optional-effect-choice";
const REANIMATION: &str = "fixed-target-reanimation";

fn none(py: Python<'_>) -> Value<'_> {
    py.None().into_bound(py)
}
fn invalid(msg: &str) -> PyErr {
    PyValueError::new_err(msg.to_owned())
}
fn thaw<'py>(value: &Value<'py>) -> PyResult<Value<'py>> {
    call(value.py(), IMM, "thaw_value", (value,), None)
}
fn frozen<'py>(value: &Value<'py>) -> PyResult<Value<'py>> {
    call(value.py(), IMM, "FrozenMap", (value,), None)
}
fn exact_text(value: &Value<'_>) -> PyResult<bool> {
    Ok(value.get_type().is(&value.py().get_type::<PyString>()) && truth(value)?)
}
fn identified(effect: &Value<'_>, module: &str, name: &str) -> PyResult<bool> {
    effect.contains(attr(effect.py(), module, name)?)
}
fn quote<'py>(text: &Value<'py>, pattern: &str) -> PyResult<Value<'py>> {
    let regex = text.py().import("quorune.compiler.regex_working_set")?;
    regex.call_method1("fullmatch", (pattern, text, regex.getattr("I")?))
}
fn resolve_caps<'py>(py: Python<'py>, caps: &[&str]) -> PyResult<Value<'py>> {
    tuple(
        py,
        &caps.iter().map(|cap| string(py, cap)).collect::<Vec<_>>(),
    )
}

fn reference_schema(py: Python<'_>) -> PyResult<Value<'_>> {
    let schema = base_player_schema(py)?;
    schema.set_item(EXCLUDED, ROLE)?;
    Ok(schema.into_any())
}
fn base_player_schema(py: Python<'_>) -> PyResult<Bound<'_, PyDict>> {
    Ok(
        fields!(py,"zones"=>PyList::new(py,["player"])?,"categories"=>PyList::new(py,["player"])?,"count"=>1),
    )
}
fn first_condition(py: Python<'_>) -> PyResult<Value<'_>> {
    Ok(fields!(py,"field"=>"caster_spell_number","op"=>"eq","value"=>1).into_any())
}
fn first(condition: &Value<'_>) -> PyResult<bool> {
    Ok(map(condition)?
        && exact_int(&get(condition, "value")?, 1)?
        && thaw(condition)?.eq(first_condition(condition.py())?)?)
}
fn printed_amount(py: Python<'_>) -> PyResult<Value<'_>> {
    let owner = "quorune.scalar_effect_amount_model";
    let origin = attr(py, owner, "ScalarAmountOrigin")?.getattr("CAST_SPELL_MANA_VALUE")?;
    call(
        py,
        owner,
        "ScalarEffectAmountSpec",
        (origin, "mana_value"),
        Some(&fields!(py,"schema_version"=>8)),
    )?
    .call_method0("to_dict")
}
fn emitted(py: Python<'_>) -> PyResult<Value<'_>> {
    Ok(fields!(py,"op"=>"damage","source"=>"$source","target"=>"$target.0","amount"=>printed_amount(py)?).into_any())
}
fn active_schema(schema: &Value<'_>) -> PyResult<bool> {
    Ok(map(schema)?
        && get(schema, EXCLUDED)?.eq(ROLE)?
        && exact_int(&get(schema, "count")?, 1)?
        && thaw(schema)?.eq(reference_schema(schema.py())?)?)
}
fn target_dependencies<'py>(
    effects: &Value<'py>,
    schema: &Value<'py>,
    mechanics: &Value<'py>,
) -> PyResult<Value<'py>> {
    let py = schema.py();
    if !active_schema(schema)?
        || !mechanics.contains(MECHANIC)?
        || effects.len()? != 1
        || !thaw(&effects.get_item(0)?)?.eq(emitted(py)?)?
    {
        return tuple(py, &[]);
    }
    let opts = fields!(py,"effects"=>(fields!(py,"op"=>"damage","source"=>"$source","target"=>"$target.0","amount"=>1),),
        "target_schema"=>base_player_schema(py)?,"mechanic_ids"=>mechanics);
    let base = call(
        py,
        TARGET_DAMAGE,
        "fixed_damage_node_capabilities",
        (),
        Some(&opts),
    )?;
    if !truth(&base)? {
        return tuple(py, &[]);
    }
    let mut caps = values(&base)?;
    caps.extend(
        [
            CAPABILITY,
            "quantity_expression.cast_spell_mana_value",
            "quantity_expression.scalar_effect_amount",
        ]
        .into_iter()
        .map(|cap| string(py, cap)),
    );
    tuple(py, &caps)
}
fn first_result<'py>(
    binding: &Value<'py>,
    body: &Value<'py>,
    card_name: &Value<'py>,
) -> PyResult<Value<'py>> {
    let py = body.py();
    if !binding
        .getattr("event")?
        .getattr("value")?
        .eq("spell.cast")?
        || !binding.getattr("active_zone")?.eq("battlefield")?
        || !binding.getattr("body")?.eq(body)?
        || !first(&binding.getattr("event_condition")?)?
        || !exact_text(card_name)?
    {
        return Ok(none(py));
    }
    let normalized = string(py, " ").call_method1("join", (body.call_method0("split")?,))?;
    let result = quote(
        &normalized,
        concat!(
            r"Choose another target player[.] (?P<source>[^.]+?) deals damage ",
            r"equal to that spell['’]s mana value to the chosen player[.]?"
        ),
    )?;
    if result.is_none() {
        return Ok(none(py));
    }
    let source = call(
        py,
        "quorune.rules.source_references",
        "SourceReferenceSpec",
        (card_name,),
        None,
    )?;
    if !truth(&source.call_method1("matches", (result.get_item("source")?,))?)? {
        return Ok(none(py));
    }
    let names = resolve_caps(
        py,
        &[
            MECHANIC,
            "cr-115-targets",
            "cr-120-damage",
            "scalar-effect-amount",
            "cast-spell-mana-value-amount",
        ],
    )?;
    let shape = tuple(
        py,
        &[
            string(py, "first-cast-other-player-value-damage-v1"),
            tuple(py, &[emitted(py)?])?,
            reference_schema(py)?,
            names,
        ],
    )?;
    tuple(py, &[shape, PyBool::new(py, false).as_any().clone()])
}

fn damaged_schema(py: Python<'_>) -> PyResult<Value<'_>> {
    let owner = "quorune.rules.graveyard_card_targets";
    let card = attr(py, owner, "PublicGraveyardCardTargetKind")?.getattr("CARD")?;
    let schema = call(py, owner, "PublicGraveyardCardTargetSpec", (card,), None)?
        .call_method0("to_target_schema")?;
    schema.del_item("count")?;
    schema.set_item("up_to", 2)?;
    schema.set_item("owner_seat", "$context.target")?;
    Ok(schema)
}
fn damaged_result(py: Python<'_>) -> PyResult<Value<'_>> {
    Ok(
        fields!(py,"op"=>"exile_public_graveyard_targets","cards"=>"$targets","maximum_targets"=>2)
            .into_any(),
    )
}
fn closed_damage(schema: &Value<'_>, effects: &Value<'_>) -> PyResult<bool> {
    let py = schema.py();
    Ok(map(schema)?
        && get(schema, "up_to")?.get_type().is(&py.get_type::<PyInt>())
        && thaw(schema)?.eq(damaged_schema(py)?)?
        && effects.len()? == 1
        && get(&effects.get_item(0)?, "maximum_targets")?
            .get_type()
            .is(&py.get_type::<PyInt>())
        && thaw(&effects.get_item(0)?)?.eq(damaged_result(py)?)?)
}

fn damage_return_schema(py: Python<'_>) -> PyResult<Value<'_>> {
    Ok(fields!(py,"zones"=>PyList::new(py,["graveyard"])?,
        "categories"=>PyList::new(py,["card"])?,"types_any"=>PyList::new(py,["creature"])?,
        "count"=>1,"owner_seat"=>"$context.target")
    .into_any())
}

fn damage_return_effect(py: Python<'_>) -> PyResult<Value<'_>> {
    let child = fields!(py,"op"=>"reanimate","card"=>"$target.0",
        "controller"=>"$controller","tapped"=>false);
    Ok(
        fields!(py,"op"=>"offer_optional_effect","player"=>"$controller",
        "effects"=>PyList::new(py,[child])?)
        .into_any(),
    )
}

fn damage_return_dependencies<'py>(
    effects: &Value<'py>,
    schema: &Value<'py>,
    mechanics: &Value<'py>,
) -> PyResult<Value<'py>> {
    let py = schema.py();
    if !map(schema)?
        || !exact_int(&get(schema, "count")?, 1)?
        || !frozen(schema)?.eq(frozen(&damage_return_schema(py)?)?)?
        || !mechanics.contains(OPTIONAL)?
        || !mechanics.contains(REANIMATION)?
        || !mechanics.contains("cr-115-targets")?
        || effects.len()? != 1
        || !frozen(&effects.get_item(0)?)?.eq(frozen(&damage_return_effect(py)?)?)?
    {
        return tuple(py, &[]);
    }
    let child = effects.get_item(0)?.get_item("effects")?.get_item(0)?;
    if !get(&child, "tapped")?.is(&PyBool::new(py, false)) {
        return tuple(py, &[]);
    }
    resolve_caps(
        py,
        &[
            DAMAGE_RETURN,
            "effect.choice.optional_fixed",
            "zone.reanimate.fixed_target",
            "target.revalidate_resolution",
            "zone.change.destination_replacement",
        ],
    )
}

fn bound_optional_reanimation(effect: &Value<'_>, actor: &Value<'_>) -> PyResult<bool> {
    let card = get(effect, "card")?;
    Ok(
        exact_fields(effect, &["op", "card", "controller", "tapped"])?
            && get(effect, "op")?.eq("reanimate")?
            && get(effect, "controller")?.eq(actor)?
            && get(effect, "tapped")?.is(&PyBool::new(effect.py(), false))
            && exact_text(&card)?
            && !truth(&card.call_method1("startswith", ("$",))?)?,
    )
}
fn source_combat_player(event: &Value<'_>, condition: &Value<'_>) -> PyResult<bool> {
    if !event.eq("damage.dealt.self")? || !map(condition)? {
        return Ok(false);
    }
    let py = event.py();
    let recipient = fields!(py,"field"=>"target_kind","op"=>"eq","value"=>"player");
    let combat = fields!(py,"field"=>"combat","op"=>"truthy","value"=>true);
    let identity = call(
        py,
        "quorune.compiler.fixed_public_event_trigger_bindings",
        "source_damage_incarnation_condition",
        (),
        None,
    )?;
    let expected =
        fields!(py,"all"=>PyList::new(py,[recipient.into_any(),combat.into_any(),identity])?);
    Ok(frozen(condition)?.eq(frozen(expected.as_any())?)?
        && condition
            .get_item("all")?
            .get_item(1)?
            .get_item("value")?
            .is(&PyBool::new(py, true)))
}
fn direct<'py>(schema: &Value<'py>, effects: &Value<'py>) -> PyResult<Value<'py>> {
    let py = schema.py();
    if !map(schema)? || !schema.contains("up_to")? {
        return Ok(schema.clone());
    }
    let failure = || {
        invalid(
            "An optional event-player target requires its exact artifact and source counter sequence",
        )
    };
    let required = ["zones", "categories", "types_any", "up_to"];
    let mut supplied = required.to_vec();
    supplied.push(if schema.contains("controller_relation")? {
        "controller_relation"
    } else {
        "controller_seat"
    });
    if !exact_int(&get(schema, "up_to")?, 1)?
        || !exact_fields(schema, &supplied)?
        || !tuple(py, &values(&schema.get_item("types_any")?)?)?.eq(("artifact",))?
        || effects.len()? != 2
    {
        return Err(failure());
    }
    let first = fields!(py,"op"=>"destroy_targets","cards"=>"$targets","maximum_targets"=>1);
    let second = fields!(py,"op"=>"place_counters","card"=>"$source.zone_object","counter"=>"+1/+1","amount"=>1,"source"=>"$source");
    if !effects.get_item(0)?.eq(first)?
        || !effects.get_item(1)?.eq(second)?
        || !exact_int(&effects.get_item(0)?.get_item("maximum_targets")?, 1)?
        || !exact_int(&effects.get_item(1)?.get_item("amount")?, 1)?
    {
        return Err(failure());
    }
    let result = dict_copy(schema)?;
    result.del_item("up_to")?;
    result.set_item("count", 1)?;
    Ok(result.into_any())
}

fn nested_context<'py>(outer: &Value<'py>) -> PyResult<Value<'py>> {
    outer.call_method1("get", ("event_context", outer))
}
fn bind_original_caster<'py>(schema: &Value<'py>, context: &Value<'py>) -> PyResult<Value<'py>> {
    let py = context.py();
    let failure =
        || invalid("The target must exclude the authenticated original first-spell caster");
    if !active_schema(schema)? || !get(context, "event")?.eq("spell.cast")? {
        return Err(failure());
    }
    let facts = nested_context(context)?;
    if !map(&facts)? {
        return Err(failure());
    }
    let version = get(&facts, "schema_version")?;
    let player = get(&facts, "player")?;
    if !version.get_type().is(&py.get_type::<PyInt>())
        || !matches!(version.extract::<i64>()?, 3..=8)
        || !exact_text(&player)?
        || truth(&player.call_method1("startswith", ("$",))?)?
        || !player.eq(get(&facts, "controller")?)?
        || !exact_text(&get(&facts, "logical_object_id")?)?
        || !exact_text(&get(&facts, "stack")?)?
        || !exact_int(&get(&facts, "caster_spell_number")?, 1)?
    {
        return Err(failure());
    }
    let schema = dict_copy(schema)?;
    schema.set_item(EXCLUDED, player)?;
    Ok(schema.into_any())
}
fn bind_schema<'py>(schema: &Value<'py>, context: &Value<'py>) -> PyResult<Value<'py>> {
    let py = schema.py();
    if !map(schema)? {
        return Ok(schema.clone());
    }
    if schema.contains(EXCLUDED)? {
        return bind_original_caster(schema, context);
    }
    if truth(&call(
        py,
        "quorune.rules.combat_damage_library_access",
        "uses_combat_damage_recipient_modes",
        (schema,),
        None,
    )?)? {
        let modes = PyDict::new(py);
        for (key, mode) in dict_copy(&schema.get_item("modes")?)?.iter() {
            let mode = dict_copy(&mode)?;
            let groups = PyList::empty(py);
            for group in mode.as_any().get_item("groups")?.try_iter()? {
                groups.append(bind_schema(&group?, context)?)?;
            }
            mode.set_item("groups", groups)?;
            modes.set_item(key, mode)?;
        }
        let result = dict_copy(schema)?;
        result.set_item("modes", modes)?;
        return Ok(result.into_any());
    }
    let schema = if identified(schema, DAMAGE_GRAVE, "DAMAGE_TARGET_BOUND_FIELD")? {
        call(
            py,
            DAMAGE_GRAVE,
            "bind_damage_graveyard_target_bound",
            (schema, context),
            None,
        )?
    } else {
        schema.clone()
    };
    let sacrifice_return = "quorune.rules.sacrifice_lesser_return";
    let schema = if identified(&schema, sacrifice_return, "FIELD")? {
        call(
            py,
            sacrifice_return,
            "bound_sacrifice_return_target",
            (&schema, context),
            None,
        )?
    } else {
        schema
    };
    let refs = attr(py, "quorune.target_forms", "EVENT_PLAYER_TARGET_REFERENCES")?;
    for field in ["controller_seat", "owner_seat"] {
        let reference = get(&schema, field)?;
        if !refs.contains(&reference)? {
            continue;
        }
        let key = reference.call_method1("removeprefix", ("$context.",))?;
        let seat = context.call_method1("get", (key,))?;
        if !exact_text(&seat)? || truth(&seat.call_method1("startswith", ("$",))?)? {
            return Err(invalid("Event-player target binding is unavailable"));
        }
        let result = dict_copy(&schema)?;
        result.set_item(field, seat)?;
        return Ok(result.into_any());
    }
    Ok(schema)
}

fn graveyard_schedule(event: &Value<'_>, condition: &Value<'_>) -> PyResult<bool> {
    let py = event.py();
    if !event.eq("step.begin")? || !map(condition)? || !exact_fields(condition, &["all"])? {
        return Ok(false);
    }
    let clauses = thaw(condition)?.get_item("all")?;
    if !clauses.is_instance_of::<PyList>() || clauses.len()? != 2 {
        return Ok(false);
    }
    let schedule = clauses.get_item(0)?;
    let predicate = clauses.get_item(1)?;
    let owner = "quorune.continuous_conditions";
    if !truth(&call(
        py,
        "quorune.rules.scheduled_player_shapes",
        "is_upkeep_participant_schedule",
        (&schedule,),
        None,
    )?)? || schedule.get_item("all")?.len()? != 2
        || !map(&predicate)?
        || !exact_fields(&predicate, &["value", "field", "op", "condition"])?
        || !get(&predicate, "value")?.is(&PyBool::new(py, true))
        || !get(&predicate, "field")?.eq(attr(
            py,
            owner,
            "FIXED_PUBLIC_STATE_INTERVENING_CONDITION_FIELD",
        )?)?
        || !get(&predicate, "op")?.eq("truthy")?
    {
        return Ok(false);
    }
    let fact = match attr(py, owner, "FixedPublicStateConditionSpec")?
        .call_method1("from_dict", (predicate.get_item("condition")?,))
    {
        Err(error)
            if error.is_instance_of::<PyTypeError>(py)
                || error.is_instance_of::<PyValueError>(py) =>
        {
            return Ok(false);
        }
        result => result?,
    };
    Ok(fact
        .getattr("kind")?
        .is(&attr(py, owner, "FixedPublicStateConditionKind")?.getattr("PUBLIC_FACT_AT_LEAST")?)
        && fact
            .getattr("fact")?
            .is(&attr(py, owner, "FixedPublicStateFact")?
                .getattr("CONTROLLER_GRAVEYARD_DISTINCT_CARD_TYPES")?))
}

fn runtime<'py>(program: &Value<'py>) -> PyResult<Value<'py>> {
    let py = program.py();
    let attached = call(
        py,
        "quorune.rules.graveyard_attached_return",
        "attached_graveyard_return_program_dependencies",
        (program,),
        None,
    )?;
    if truth(&attached)? {
        return Ok(attached);
    }
    let snapshot = program.getattr("target_schema")?;
    let coverage = program.getattr("coverage")?;
    let effect = program.getattr("effects")?;
    let when = program.getattr("event")?;
    let condition = program.getattr("event_condition")?;
    let caps = program.getattr("capability_dependencies")?;
    let battlefield = program.getattr("active_zone")?.eq("battlefield")?;
    if when.eq("damage.dealt.controlled_subtype_combat_player")?
        || caps.contains("trigger.event.controlled_cat_combat_player_destroy")?
        || coverage.contains("controlled-cat-combat-player-destroy")?
    {
        let grouped_destruction = call(
            py,
            "quorune.rules.controlled_subtype_damage_batch",
            "damaged_player_destroy_program_dependencies",
            (program,),
            None,
        )?;
        if truth(&grouped_destruction)? {
            return Ok(grouped_destruction);
        }
    }
    if (map(&snapshot)? && snapshot.contains(EXCLUDED)?) || caps.contains(CAPABILITY)? {
        let required = target_dependencies(&effect, &snapshot, &coverage)?;
        if !truth(&required)?
            || !first(&condition)?
            || !when.eq("spell.cast")?
            || !battlefield
            || !program.getattr("cost_schema")?.is_none()
            || truth(&program.getattr("handlers")?)?
            || !program.getattr("trigger_limit")?.is_none()
        {
            return Err(invalid(
                "First-spell damage requires its actual caster exclusion, sealed value and one player target",
            ));
        }
        return Ok(required);
    }
    let control = call(
        py,
        "quorune.rules.control_capability_shapes",
        "damaged_player_artifact_control_runtime_dependencies",
        (program,),
        None,
    )?;
    if truth(&control)? {
        return Ok(control);
    }
    let linked = attr(py, DAMAGE_GRAVE, "DAMAGE_GRAVEYARD_OUTCOME_CAPABILITY")?;
    if caps.contains(&linked)?
        || (map(&snapshot)? && identified(&snapshot, DAMAGE_GRAVE, "DAMAGE_TARGET_BOUND_FIELD")?)
    {
        let result = call(
            py,
            DAMAGE_GRAVE,
            "targeted_graveyard_outcome_runtime_dependencies",
            (program,),
            None,
        )?;
        if !result.contains(linked)? {
            return Err(invalid(
                "Damage-linked graveyard targets require their complete committed outcome",
            ));
        }
        return Ok(result);
    }
    if caps.contains(DAMAGE_RETURN)?
        || get(&program.getattr("provenance")?, "template_id")?.eq(DAMAGE_RETURN_TEMPLATE)?
        || (map(&snapshot)?
            && get(&snapshot, "owner_seat")?.eq("$context.target")?
            && coverage.contains(REANIMATION)?)
    {
        let required = damage_return_dependencies(&effect, &snapshot, &coverage)?;
        if !truth(&required)?
            || !battlefield
            || !source_combat_player(&when, &condition)?
            || !program.getattr("cost_schema")?.is_none()
            || truth(&program.getattr("handlers")?)?
            || !program.getattr("trigger_limit")?.is_none()
        {
            return Err(invalid(
                "Damaged-player reanimation requires its original combat occurrence and announced creature card",
            ));
        }
        return Ok(required);
    }
    let grave = "zone.exile.damaged_player_graveyard_targets";
    if caps.contains(grave)? || (map(&snapshot)? && snapshot.contains("owner_seat")?) {
        if !battlefield
            || !source_combat_player(&when, &condition)?
            || !closed_damage(&snapshot, &effect)?
        {
            return Err(invalid(
                "Damaged-player graveyard targets require the original source combat damage and bounded exile",
            ));
        }
        return resolve_caps(py, &[grave, "target.revalidate_resolution"]);
    }
    if !map(&snapshot)? {
        return tuple(py, &[]);
    }
    let player = get(&snapshot, "controller_seat")?;
    if player.eq("$context.defender")? {
        let required = call(
            py,
            "quorune.rules.karazikar_attacks",
            "runtime_dependencies",
            (program,),
            None,
        )?;
        if !truth(&required)? {
            return Err(invalid(
                "Attacked-player target needs its original direct-attack result",
            ));
        }
        return Ok(required);
    }
    if !attr(py, "quorune.target_forms", "EVENT_PLAYER_TARGET_REFERENCES")?.contains(&player)? {
        return tuple(py, &[]);
    }
    if player.eq("$context.defending_player")? && effect.len()? == 1 {
        let descriptor = get(&effect.get_item(0)?, "subtype_set_result")?;
        if map(&descriptor)? && get(&descriptor, "scope")?.eq("attacked_player_creature")? {
            return call(
                py,
                "quorune.rules.creature_subtype_set_results",
                "creature_subtype_set_runtime_dependencies",
                (program,),
                None,
            );
        }
    }
    if when.eq("step.begin")? && player.eq("$context.player")? {
        let upkeep_loss = call(
            py,
            "quorune.rules.upkeep_player_loss_counter",
            "upkeep_player_loss_program_dependencies",
            (program,),
            None,
        )?;
        if truth(&upkeep_loss)? {
            return Ok(upkeep_loss);
        }
        let expected = fields!(py,"zones"=>PyList::new(py,["battlefield"])?,"categories"=>PyList::new(py,["permanent"])?,"count"=>1,
            "types_any"=>PyList::new(py,["creature"])?,"controller_seat"=>"$context.player");
        let mut present = true;
        for tag in [
            attr(
                py,
                "quorune.ability_fragments",
                "CURRENT_ABILITY_FRAGMENT_COVERAGE",
            )?,
            string(py, "intervening_condition"),
            attr(
                py,
                "quorune.continuous_conditions",
                "FIXED_PUBLIC_STATE_INTERVENING_COVERAGE",
            )?,
        ] {
            present &= coverage.contains(tag)?;
        }
        if !battlefield
            || !thaw(&snapshot)?.eq(expected)?
            || !exact_int(&snapshot.get_item("count")?, 1)?
            || truth(&program.getattr("handlers")?)?
            || !program.getattr("cost_schema")?.is_none()
            || !program.getattr("trigger_limit")?.is_none()
            || !program.getattr("destination")?.is_none()
            || !present
            || !graveyard_schedule(&when, &condition)?
            || effect.len()? != 1
            || !effect
                .get_item(0)?
                .eq(fields!(py,"op"=>"tap","card"=>"$target.0"))?
        {
            return Err(invalid(
                "An upkeep-player creature tap requires its exact opponent schedule and graveyard condition",
            ));
        }
        return tuple(
            py,
            &[
                attr(
                    py,
                    "quorune.rules.scheduled_player_shapes",
                    "SCHEDULED_PLAYER_CAPABILITY",
                )?,
                string(py, "trigger.condition.fixed_public_state"),
                string(py, "permanent.tap.effect"),
                string(py, "target.revalidate_resolution"),
            ],
        );
    }
    let provoke = call(
        py,
        "quorune.rules.provoke_shapes",
        "provoke_program_runtime_dependencies",
        (program,),
        None,
    )?;
    if truth(&provoke)? {
        return Ok(provoke);
    }
    let direct = direct(&snapshot, &effect)?;
    attr(
        py,
        "quorune.compiler.direct_target",
        "DirectPermanentTargetSpec",
    )?
    .call_method1("from_target_schema", (&direct,))?;
    if !direct.is(&snapshot)
        && (!player.eq("$context.target")? || !source_combat_player(&when, &condition)?)
    {
        return Err(invalid(
            "Optional artifact targets require current source combat damage to a player",
        ));
    }
    if !battlefield
        || !truth(&call(
            py,
            "quorune.rules.event_player_result_shapes",
            "_event_player_reference_is_closed",
            (program, &player),
            None,
        )?)?
    {
        return Err(invalid(
            "Event-player target lacks its closed occurrence scope",
        ));
    }
    resolve_caps(py, &["target.revalidate_resolution"])
}

fn progress_partition<'py>(binding: &Value<'py>, body: &Value<'py>) -> PyResult<Value<'py>> {
    let py = body.py();
    let line = body.call_method0("casefold")?;
    let text = concat!(
        "exile up to that many target cards from their graveyard. ",
        "put a +1/+1 counter on this creature for each creature card exiled this way. ",
        "you gain 1 life for each noncreature card exiled this way."
    );
    if !line.eq(text)?
        || !source_combat_player(
            &binding.getattr("event")?.getattr("value")?,
            &binding.getattr("event_condition")?,
        )?
    {
        return Ok(none(py));
    }
    let committed = call(
        py,
        DAMAGE_GRAVE,
        "damage_graveyard_outcome_template",
        (),
        None,
    )?;
    let scope = tuple(
        py,
        &[
            string(py, "exile"),
            string(py, "cr-115-targets"),
            attr(
                py,
                "quorune.compiler.fixed_homogeneous_target_sets",
                "FIXED_HOMOGENEOUS_TARGET_SET_MECHANIC",
            )?,
        ],
    )?;
    let compiled = tuple(
        py,
        &[
            string(py, "damage-linked-graveyard-exile-outcome-v2"),
            tuple(py, &[committed.get_item(0)?])?,
            committed.get_item(1)?,
            scope,
        ],
    )?;
    tuple(py, &[compiled, PyBool::new(py, false).as_any().clone()])
}
fn compiler<'py>(
    binding: &Value<'py>,
    body: &Value<'py>,
    compile: &Value<'py>,
    card_name: &Value<'py>,
) -> PyResult<Value<'py>> {
    let py = body.py();
    let new = first_result(binding, body, card_name)?;
    if !new.is_none() {
        return Ok(new);
    }
    let partition = progress_partition(binding, body)?;
    if !partition.is_none() {
        return Ok(partition);
    }
    let event = binding.getattr("event")?.getattr("value")?;
    let condition = binding.getattr("event_condition")?;
    if binding.getattr("body")?.eq(body)?
        && binding.getattr("active_zone")?.eq("battlefield")?
        && source_combat_player(&event, &condition)?
        && !quote(
            body,
            concat!(
                r"you may put target creature card from that player['’]s graveyard ",
                r"onto the battlefield under your control[.]"
            ),
        )?
        .is_none()
    {
        let compiled = tuple(
            py,
            &[
                string(py, DAMAGE_RETURN_TEMPLATE),
                tuple(py, &[damage_return_effect(py)?])?,
                damage_return_schema(py)?,
                resolve_caps(py, &[OPTIONAL, REANIMATION, "cr-115-targets"])?,
            ],
        )?;
        return tuple(py, &[compiled, PyBool::new(py, false).as_any().clone()]);
    }
    if !quote(
        body,
        r"exile up to two target cards from that player['’]s graveyard[.]",
    )?
    .is_none()
        && source_combat_player(&event, &condition)?
    {
        let mechanics = tuple(
            py,
            &[
                string(py, "exile"),
                string(py, "cr-115-targets"),
                attr(
                    py,
                    "quorune.compiler.fixed_homogeneous_target_sets",
                    "FIXED_HOMOGENEOUS_TARGET_SET_MECHANIC",
                )?,
            ],
        )?;
        let compiled = tuple(
            py,
            &[
                string(py, "damaged-player-graveyard-exile-v1"),
                tuple(py, &[damaged_result(py)?])?,
                damaged_schema(py)?,
                mechanics,
            ],
        )?;
        return tuple(py, &[compiled, PyBool::new(py, false).as_any().clone()]);
    }
    let regex = py.import("quorune.compiler.regex_working_set")?;
    let terms = regex.call_method1(
        "finditer",
        (
            r"\b(?P<player>defending player|that player) controls\b",
            body,
            regex.getattr("I")?,
        ),
    )?;
    let terms = values(&terms)?;
    if terms.len() != 1 {
        return Ok(none(py));
    }
    let term = &terms[0];
    let subject = term.get_item("player")?.call_method0("casefold")?;
    let after = body
        .call_method0("casefold")?
        .call_method1("removesuffix", (".",))?;
    let scheduled = subject.eq("that player")?
        && after.eq("tap target creature that player controls")?
        && graveyard_schedule(&event, &condition)?;
    let seat = if scheduled {
        string(py, "$context.player")
    } else {
        call(
            py,
            "quorune.compiler.event_player_results",
            "_event_player",
            (binding, &subject),
            None,
        )?
    };
    if !attr(py, "quorune.target_forms", "EVENT_PLAYER_TARGET_REFERENCES")?.contains(&seat)? {
        return Ok(none(py));
    }
    // Python's regex match supplies character indices, including non-ASCII card names.
    let start = term.call_method0("start")?.extract::<isize>()?;
    let end = term.call_method0("end")?.extract::<isize>()?;
    let left = pyo3::types::PySlice::new(py, 0, start, 1);
    let right = pyo3::types::PySlice::new(py, end, body.len()? as isize, 1);
    let text = format!(
        "{}you control{}",
        body.get_item(left)?.str()?,
        body.get_item(right)?.str()?
    );
    let mut normalized = string(py, &text);
    let sequence = quote(
        &normalized,
        concat!(
            r"(?P<destroy>destroy up to one target artifact you control) and ",
            r"(?P<counter>put a \+1/\+1 counter on [^.]+)[.]"
        ),
    )?;
    if !sequence.is_none() {
        if !seat.eq("$context.target")? || !source_combat_player(&event, &condition)? {
            return Ok(none(py));
        }
        normalized = string(
            py,
            &format!(
                "{}. {}.",
                sequence.get_item("destroy")?.str()?,
                sequence.get_item("counter")?.str()?
            ),
        );
    }
    let output = compile.call1((normalized,))?;
    if output.is_none() {
        return Ok(output);
    }
    let built = output.get_item(0)?;
    let source = output.get_item(1)?;
    let name = built.get_item(0)?;
    let effects = built.get_item(1)?;
    let schema = built.get_item(2)?;
    let prepared = (|| -> PyResult<(Value<'py>, Value<'py>)> {
        let projected = direct(&schema, &effects)?;
        let parsed = attr(
            py,
            "quorune.compiler.direct_target",
            "DirectPermanentTargetSpec",
        )?
        .call_method1("from_target_schema", (&projected,))?;
        Ok((projected, parsed))
    })();
    let (projected, target) = match prepared {
        Err(err)
            if err.is_instance_of::<PyTypeError>(py) || err.is_instance_of::<PyValueError>(py) =>
        {
            return Ok(none(py));
        }
        value => value?,
    };
    if !target.getattr("controller_relation")?.eq("you")?
        || !target.getattr("controller_seat")?.is_none()
    {
        return Ok(none(py));
    }
    let changed = call(
        py,
        "dataclasses",
        "replace",
        (target,),
        Some(&fields!(py,"controller_relation"=>"any","controller_seat"=>seat)),
    )?;
    let result = changed.call_method0("to_target_schema")?;
    if !projected.is(&schema) {
        if sequence.is_none() {
            return Ok(none(py));
        }
        result.del_item("count")?;
        result.set_item("up_to", 1)?;
    }
    let suffix = if subject.eq("defending player")? {
        "-defending-player"
    } else {
        "-event-player"
    };
    let label = string(py, &format!("{}{suffix}", name.str()?));
    let shape = tuple(py, &[label, effects, result, built.get_item(3)?])?;
    tuple(
        py,
        &[
            shape,
            PyBool::new(py, truth(&source)? || scheduled)
                .as_any()
                .clone(),
        ],
    )
}

#[pyclass(module = "_np_rules_native")]
pub struct EventPlayerTargets;
#[pymethods]
impl EventPlayerTargets {
    #[staticmethod]
    fn damage_return_node<'py>(
        effects: &Value<'py>,
        schema: &Value<'py>,
        mechanics: &Value<'py>,
    ) -> PyResult<Value<'py>> {
        damage_return_dependencies(effects, schema, mechanics)
    }

    #[staticmethod]
    fn bound_optional_reanimation(effect: &Value<'_>, actor: &Value<'_>) -> PyResult<bool> {
        bound_optional_reanimation(effect, actor)
    }

    #[staticmethod]
    fn upkeep_random_discard_text(body: &str) -> bool {
        body.split_whitespace()
            .collect::<Vec<_>>()
            .join(" ")
            .eq_ignore_ascii_case("That player discards a card at random.")
    }

    #[staticmethod]
    fn first_main_charge_mana_text(body: &str) -> bool {
        body.split_whitespace()
            .collect::<Vec<_>>()
            .join(" ")
            .eq_ignore_ascii_case(concat!(
                "Remove all charge counters from this artifact. ",
                "Add one mana of any color for each charge counter removed this way.",
            ))
    }

    #[staticmethod]
    fn enchanted_player_graveyard_mill(body: &str) -> bool {
        let text = body.split_whitespace().collect::<Vec<_>>().join(" ");
        text.eq_ignore_ascii_case(concat!(
            "Enchanted player mills X cards, where X is the number of cards put into their ",
            "graveyard from anywhere this turn.",
        ))
    }

    #[staticmethod]
    fn upkeep_dungeon_untap_text(body: &str) -> bool {
        let text = body
            .replace('’', "'")
            .split_whitespace()
            .collect::<Vec<_>>()
            .join(" ");
        text.eq_ignore_ascii_case(concat!(
            "Untap a creature you control. ",
            "If you've completed a dungeon, untap all creatures you control instead.",
        ))
    }

    #[staticmethod]
    fn opponent_upkeep_life_loss_counter(body: &str) -> bool {
        let text = body.split_whitespace().collect::<Vec<_>>().join(" ");
        text.eq_ignore_ascii_case(concat!(
            "They lose 1 life and you put a -1/-1 counter on up to one target creature ",
            "they control.",
        ))
    }

    #[staticmethod]
    fn grouped_cat_damage_destroy_text(material: &str) -> Option<&'static str> {
        const PREFIX: &str =
            "Whenever one or more Cats you control deal combat damage to a player, ";
        const BODY: &str = "destroy up to one target artifact or enchantment that player controls.";
        let head = material.get(..PREFIX.len())?;
        let body = material.get(PREFIX.len()..)?;
        (head.eq_ignore_ascii_case(PREFIX) && body.eq_ignore_ascii_case(BODY)).then_some(BODY)
    }

    #[staticmethod]
    fn schema(py: Python<'_>) -> PyResult<Value<'_>> {
        reference_schema(py)
    }
    #[staticmethod]
    fn private_top_two_spell_text(text: &str) -> bool {
        text.replace('’', "'").eq_ignore_ascii_case(concat!(
            "Exile the top two cards of target opponent's library face down. ",
            "You may look at and play those cards for as long as they remain exiled.",
        ))
    }

    #[staticmethod]
    fn effect(py: Python<'_>) -> PyResult<Value<'_>> {
        emitted(py)
    }
    #[staticmethod]
    fn node<'py>(
        effects: &Value<'py>,
        schema: &Value<'py>,
        mechanics: &Value<'py>,
    ) -> PyResult<Value<'py>> {
        target_dependencies(effects, schema, mechanics)
    }
    #[staticmethod]
    fn damaged_schema(py: Python<'_>) -> PyResult<Value<'_>> {
        damaged_schema(py)
    }
    #[staticmethod]
    fn damaged_effect(py: Python<'_>) -> PyResult<Value<'_>> {
        damaged_result(py)
    }
    #[staticmethod]
    fn closed_damage(schema: &Value<'_>, effects: &Value<'_>) -> PyResult<bool> {
        closed_damage(schema, effects)
    }
    #[staticmethod]
    fn source_combat(event: &Value<'_>, condition: &Value<'_>) -> PyResult<bool> {
        source_combat_player(event, condition)
    }
    #[staticmethod]
    fn direct<'py>(schema: &Value<'py>, effects: &Value<'py>) -> PyResult<Value<'py>> {
        direct(schema, effects)
    }
    #[staticmethod]
    fn bind<'py>(schema: &Value<'py>, context: &Value<'py>) -> PyResult<Value<'py>> {
        bind_schema(schema, context)
    }
    #[staticmethod]
    fn upkeep(event: &Value<'_>, condition: &Value<'_>) -> PyResult<bool> {
        graveyard_schedule(event, condition)
    }
    #[staticmethod]
    fn dependencies<'py>(program: &Value<'py>) -> PyResult<Value<'py>> {
        runtime(program)
    }
    #[staticmethod]
    fn compiler<'py>(
        binding: &Value<'py>,
        body: &Value<'py>,
        compile: &Value<'py>,
        card_name: &Value<'py>,
    ) -> PyResult<Value<'py>> {
        compiler(binding, body, compile, card_name)
    }
}
