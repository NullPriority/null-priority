//! Native scalar resolution over the engine's existing stack and state APIs.

use pyo3::exceptions::{PyKeyError, PyTypeError, PyValueError};
use pyo3::prelude::*;
use pyo3::types::{PyDict, PyFloat, PyInt, PyList, PySet, PyString, PyTuple};

use np_python_bridge::python_scalar_bridge::{
    Value, attr, call, dict_copy, exact_fields, fields, get, map, query_amount_error, sequence,
    tuple, wrap_query_error,
};

const OWNER: &str = "quorune.scalar_effect_amounts";
const MODEL: &str = "quorune.scalar_effect_amount_model";
const HISTORY: &str = "quorune.public_history_query_model";
const REFERENCE_CONTEXT: &str = "scalar_reference_snapshots";

fn whole(value: &Value<'_>) -> bool {
    value.get_type().is(&value.py().get_type::<PyInt>())
}

fn text(value: &Value<'_>) -> PyResult<bool> {
    Ok(value.get_type().is(&value.py().get_type::<PyString>()) && value.is_truthy()?)
}

fn role(spec: &Value<'_>) -> PyResult<String> {
    spec.getattr("origin")?.getattr("value")?.extract()
}

fn is_target(role: &str) -> bool {
    matches!(
        role,
        "target_characteristic" | "target_graveyard_mana_value" | "target_creature_power"
    )
}

fn role_key(role: &str) -> &str {
    if role == "source_characteristic" {
        "source"
    } else {
        role
    }
}

fn named_get<'py>(mapping: &Value<'py>, key: &Value<'py>) -> PyResult<Value<'py>> {
    mapping.call_method1("get", (key,))
}

fn context_origin<'py>(context: &Value<'py>) -> PyResult<Value<'py>> {
    context.call_method1("get", ("event_context", context))
}

fn snapshot_flags(spec: &Value<'_>) -> PyResult<(bool, bool)> {
    Ok((
        spec.getattr("reads_source_counters")?.is_truthy()?,
        spec.getattr("reads_source_mutation_count")?.is_truthy()?,
    ))
}

fn current_card<'py>(host: &Value<'py>, reference: &Value<'py>) -> PyResult<Value<'py>> {
    let py = host.py();
    for card in host
        .getattr("state")?
        .getattr("cards")?
        .call_method0("values")?
        .try_iter()?
    {
        let card = card?;
        if card.getattr("ref")?.eq(reference)? {
            return Ok(card);
        }
    }
    Ok(py.None().into_bound(py))
}

fn original_source<'py>(host: &Value<'py>, item: &Value<'py>) -> PyResult<Value<'py>> {
    let mut id = item.getattr("source_object_id")?;
    if !id.is_truthy()? {
        id = item.getattr("card_object_id")?
    }
    let cards = host.getattr("state")?.getattr("cards")?;
    if id.is_truthy()? {
        named_get(&cards, &id)
    } else {
        get(&cards, "")
    }
}

fn source_identity_is_current(card: &Value<'_>, context: &Value<'_>) -> PyResult<bool> {
    Ok(!card.is_none()
        && card
            .getattr("logical_object_id")?
            .eq(get(context, "source_logical_object_id")?)?)
}

fn one_target<'py>(item: &Value<'py>) -> PyResult<Option<Value<'py>>> {
    let targets = item.getattr("targets")?;
    if targets.len()? != 1 {
        return Ok(None);
    }
    let reference = targets.get_item(0)?;
    Ok((!reference.is_none()).then_some(reference))
}

fn matching_target<'py>(
    host: &Value<'py>,
    context: &Value<'py>,
    target: &Value<'py>,
) -> PyResult<Value<'py>> {
    let py = host.py();
    let snapshots = get(context, "target_snapshots")?;
    if !map(&snapshots)? {
        return Ok(py.None().into_bound(py));
    }
    let original = named_get(&snapshots, target)?;
    if !map(&original)? {
        return Ok(py.None().into_bound(py));
    }
    let card = current_card(host, target)?;
    if !card.is_none()
        && card
            .getattr("zone_change_counter")?
            .eq(get(&original, "zone_change_counter")?)?
    {
        return Ok(card);
    }
    Ok(py.None().into_bound(py))
}

fn public_event_mana_value(spec: &Value<'_>, item: &Value<'_>) -> PyResult<bool> {
    if role(spec)? != "event_object_characteristic"
        || !spec.getattr("characteristic")?.eq("mana_value")?
    {
        return Ok(false);
    }
    let event = get(&item.getattr("context")?, "event")?;
    Ok(event.eq("permanent.enter")?
        || event.eq(attr(
            item.py(),
            "quorune.saga_lifecycle",
            "FINAL_SAGA_CHAPTER_RESOLVED_EVENT",
        )?)?)
}

fn source_mutation_count<'py>(card: &Value<'py>) -> PyResult<Value<'py>> {
    let composition = card.getattr("permanent_composition")?;
    if composition.is_none() {
        return Ok(0i32.into_pyobject(card.py())?.into_any());
    }
    composition.call_method1("validate_carrier", (card,))?;
    composition.getattr("topology")?.getattr("mutation_count")
}

fn snapshot<'py>(
    host: &Value<'py>,
    card: &Value<'py>,
    characteristics: &Value<'py>,
    include_counters: bool,
    include_mutations: bool,
    requested_characteristic: &Value<'py>,
) -> PyResult<Bound<'py, PyDict>> {
    let py = host.py();
    let data = if characteristics.is_none() {
        host.call_method1("_effective_card_data", (card,))?
    } else {
        dict_copy(characteristics)?.into_any()
    };
    let zone = card.getattr("zone")?;
    let result = fields!(py, "object_id" => card.getattr("object_id")?, "logical_object_id" => card.getattr("logical_object_id")?,
                         "ref" => card.getattr("ref")?, "zone" => &zone);
    if requested_characteristic.eq("mana_value")? {
        for field in ["power", "toughness"] {
            result.set_item(field, py.None())?
        }
    } else {
        let line = get(&data, "type_line")?;
        let line = if line.is_truthy()? {
            line.str()?.to_str()?.to_owned()
        } else {
            String::new()
        };
        let creature = host
            .call_method1("_type_parts", (line,))?
            .get_item(0)?
            .contains("creature")?;
        let has_stats = creature || !zone.eq("battlefield")?;
        for field in ["power", "toughness"] {
            if !has_stats || (!creature && get(&data, field)?.is_none()) {
                result.set_item(field, 0)?;
            } else {
                result.set_item(
                    field,
                    call(
                        py,
                        "quorune.object_query",
                        "exact_numeric_characteristic",
                        (card, &data, field),
                        None,
                    )?,
                )?;
            }
        }
    }
    result.set_item(
        "mana_value",
        data.call_method1("get", ("mana_value", get(&data, "cmc")?))?,
    )?;
    if include_counters {
        result.set_item("counters", dict_copy(&card.getattr("counters")?)?)?
    }
    if include_mutations {
        result.set_item("mutation_count", source_mutation_count(card)?)?
    }
    Ok(result)
}

fn snapshot_callback<'py>(
    host: &Value<'py>,
    card: &Value<'py>,
    kwargs: &Bound<'py, PyDict>,
) -> PyResult<Value<'py>> {
    attr(host.py(), OWNER, "_snapshot")?.call((host, card), Some(kwargs))
}

fn resolve_reference<'py>(
    host: &Value<'py>,
    item: &Value<'py>,
    spec: &Value<'py>,
    phased_lki: bool,
) -> PyResult<Value<'py>> {
    let py = host.py();
    let context = item.getattr("context")?;
    let sealed = context.call_method1("setdefault", (REFERENCE_CONTEXT, PyDict::new(py)))?;
    if !sealed.is_instance_of::<PyDict>() {
        return Err(query_amount_error(
            py,
            "Scalar reference continuation is malformed",
        ));
    }
    let role = role(spec)?;
    let key = role_key(&role);
    let (reads_counters, reads_mutations) = snapshot_flags(spec)?;
    let graveyard = role == "target_graveyard_mana_value";
    let mut original = get(&sealed, key)?;
    let target = if is_target(&role) {
        Some(one_target(item)?.ok_or_else(|| {
            query_amount_error(py, "Scalar characteristic requires its single target")
        })?)
    } else {
        None
    };
    if original.is_none() {
        if role == "source_characteristic" {
            let card = original_source(host, item)?;
            if !source_identity_is_current(&card, &context)? {
                return Err(query_amount_error(
                    py,
                    "Scalar source identity is unavailable",
                ));
            }
            original = snapshot_callback(
                host,
                &card,
                &fields!(py, "include_counters" => reads_counters, "include_mutations" => reads_mutations),
            )?;
        } else if let Some(reference) = &target {
            let card = matching_target(host, &context, reference)?;
            if card.is_none() {
                return Err(query_amount_error(
                    py,
                    "Scalar target identity is unavailable",
                ));
            }
            if graveyard && !card.getattr("zone")?.eq("graveyard")? {
                return Err(query_amount_error(
                    py,
                    "Scalar graveyard target left its expected public zone",
                ));
            }
            let requested = graveyard.then_some("mana_value");
            original = snapshot_callback(
                host,
                &card,
                &fields!(py, "requested_characteristic" => requested),
            )?;
        } else {
            let event = context_origin(&context)?;
            if !map(&event)? {
                return Err(query_amount_error(
                    py,
                    "Scalar event reference is unavailable",
                ));
            }
            let reference = get(&event, "card")?;
            let identity = get(&event, "card_object_identity")?;
            let card = current_card(host, &reference)?;
            if !text(&identity)? || card.is_none() {
                return Err(query_amount_error(
                    py,
                    "Scalar event object identity is unavailable",
                ));
            }
            original = fields!(py, "ref" => reference, "object_id" => card.getattr("object_id")?, "logical_object_id" => identity,
                               "zone" => "battlefield", "power" => get(&event, "power")?, "toughness" => get(&event, "toughness")?,
                               "mana_value" => get(&event, "mana_value")?).into_any();
        }
    }
    let mut expected = vec![
        "ref",
        "object_id",
        "logical_object_id",
        "zone",
        "power",
        "toughness",
        "mana_value",
    ];
    if reads_mutations {
        expected.push("mutation_count")
    }
    if map(&original)? && original.contains("counters")? {
        expected.push("counters")
    }
    if !map(&original)? || !exact_fields(&original, &expected)? {
        return Err(query_amount_error(
            py,
            "Scalar characteristic snapshot is malformed",
        ));
    }
    let zone = original.get_item("zone")?;
    let object = original.get_item("object_id")?;
    let identity = original.get_item("logical_object_id")?;
    if graveyard {
        let message = "Scalar graveyard snapshot lost its target or expected public zone";
        let target = target
            .as_ref()
            .ok_or_else(|| query_amount_error(py, message))?;
        if !zone.eq("graveyard")? || !original.get_item("ref")?.eq(target)? {
            return Err(query_amount_error(py, message));
        }
    }
    if reads_mutations
        && (!zone.eq("battlefield")?
            || !object.eq(item.getattr("source_object_id")?)?
            || !identity.eq(get(&context, "source_logical_object_id")?)?)
    {
        return Err(query_amount_error(
            py,
            "The mutation count lost its original battlefield source identity",
        ));
    }
    sealed.set_item(key, dict_copy(&original)?)?;
    let cards = host.getattr("state")?.getattr("cards")?;
    let current = named_get(&cards, &object)?;
    if current.is_none()
        || !current.getattr("logical_object_id")?.eq(identity)?
        || !current.getattr("zone")?.eq(zone)?
    {
        return Ok(original);
    }
    let event_lki = public_event_mana_value(spec, item)?;
    if current.getattr("phased_out")?.is_truthy()? {
        if (phased_lki && role == "source_characteristic") || event_lki {
            return Ok(original);
        }
        return Err(query_amount_error(
            py,
            "Scalar characteristic object is phased out",
        ));
    }
    let requested = if event_lki || graveyard {
        spec.getattr("characteristic")?
    } else {
        py.None().into_bound(py)
    };
    let kwargs = fields!(py, "include_counters" => original.contains("counters")? || reads_counters,
                         "include_mutations" => original.contains("mutation_count")? || reads_mutations,
                         "requested_characteristic" => requested);
    snapshot_callback(host, &current, &kwargs)
}

fn reference_identity<'py>(
    host: &Value<'py>,
    item: &Value<'py>,
    spec: &Value<'py>,
) -> PyResult<Value<'py>> {
    let py = host.py();
    let context = item.getattr("context")?;
    let role = role(spec)?;
    let saved = get(&context, REFERENCE_CONTEXT)?;
    if map(&saved)? {
        let original = get(&saved, role_key(&role))?;
        if map(&original)? {
            let fields = [
                get(&original, "object_id")?,
                get(&original, "logical_object_id")?,
                get(&original, "zone")?,
            ];
            for field in &fields {
                if !text(field)? {
                    return Ok(py.None().into_bound(py));
                }
            }
            return tuple(py, &fields);
        }
    }
    if role == "source_characteristic" {
        let card = original_source(host, item)?;
        if source_identity_is_current(&card, &context)? {
            return tuple(
                py,
                &[
                    card.getattr("object_id")?,
                    get(&context, "source_logical_object_id")?,
                    card.getattr("zone")?,
                ],
            );
        }
    } else if is_target(&role) {
        if let Some(target) = one_target(item)? {
            let card = matching_target(host, &context, &target)?;
            if !card.is_none() {
                let zone = if role == "target_graveyard_mana_value" {
                    "graveyard"
                } else {
                    "battlefield"
                };
                return tuple(
                    py,
                    &[
                        card.getattr("object_id")?,
                        card.getattr("logical_object_id")?,
                        PyString::new(py, zone).into_any(),
                    ],
                );
            }
        }
    } else {
        let event = context_origin(&context)?;
        if map(&event)? {
            let card = current_card(host, &get(&event, "card")?)?;
            if !card.is_none() {
                return tuple(
                    py,
                    &[
                        card.getattr("object_id")?,
                        get(&event, "card_object_identity")?,
                        PyString::new(py, "battlefield").into_any(),
                    ],
                );
            }
        }
    }
    Ok(py.None().into_bound(py))
}

fn shared_counter_result_amount<'py>(effects: &Value<'py>) -> PyResult<Value<'py>> {
    let py = effects.py();
    if effects.len()? != 3 {
        return Ok(py.None().into_bound(py));
    }
    let placement = effects.get_item(0)?;
    let production = effects.get_item(1)?;
    let damage = effects.get_item(2)?;
    let token_operation = attr(
        py,
        "quorune.fixed_token_production",
        "FIXED_DISTRIBUTED_TOKEN_OPERATION",
    )?;
    if !get(&placement, "op")?.eq("place_counters")?
        || !get(&production, "op")?.eq(token_operation)?
        || !get(&damage, "op")?.eq("damage_fixed_set")?
    {
        return Ok(py.None().into_bound(py));
    }
    let token = get(&production, "token")?;
    if !map(&token)? {
        return Ok(py.None().into_bound(py));
    }
    let amount = get(&token, "quantity")?;
    if !map(&amount)?
        || !amount.eq(get(&damage, "amount")?)?
        || !get(&placement, "card")?.eq("$source.zone_object")?
        || !get(&damage, "source")?.eq("$source")?
    {
        return Ok(py.None().into_bound(py));
    }
    let spec = scalar_from_wire(&amount)?;
    if spec.getattr("reads_source_counters")?.is_truthy()?
        && !spec.getattr("binding_id")?.is_none()
        && spec
            .getattr("counter_name")?
            .eq(get(&placement, "counter")?)?
    {
        return Ok(amount);
    }
    Ok(py.None().into_bound(py))
}

fn scalar_from_wire<'py>(wire: &Value<'py>) -> PyResult<Value<'py>> {
    attr(wire.py(), MODEL, "ScalarEffectAmountSpec")?.call_method1("from_dict", (wire,))
}

fn reference_callback<'py>(
    host: &Value<'py>,
    item: &Value<'py>,
    spec: &Value<'py>,
    use_phased_source_lki: bool,
) -> PyResult<Value<'py>> {
    let py = host.py();
    let kwargs = fields!(py, "use_phased_source_lki" => use_phased_source_lki);
    attr(py, OWNER, "_reference")?.call((host, item, spec), Some(&kwargs))
}

fn scalar_refs_for_departure<'py>(
    host: &Value<'py>,
    cards: &Value<'py>,
    phase_out: bool,
) -> PyResult<()> {
    let py = host.py();
    let departing = PyDict::new(py);
    for card in cards.try_iter()? {
        let card = card?;
        if card.getattr("zone")?.eq("battlefield")? || card.getattr("zone")?.eq("graveyard")? {
            departing.set_item(card.getattr("object_id")?, card)?;
        }
    }
    if departing.is_empty() {
        return Ok(());
    }
    let mut updates = Vec::new();
    for item in host.getattr("state")?.getattr("stack")?.try_iter()? {
        let item = item?;
        let key = item.getattr("semantic_key")?;
        if !key.is_truthy()? {
            continue;
        }
        let program = named_get(&host.getattr("semantics")?, &key)?;
        if program.is_none() {
            continue;
        }
        let effects = program.getattr("effects")?;
        let specs = call(py, MODEL, "scalar_amount_specs", (&effects,), None)?;
        let mut phased_lki = false;
        for spec in specs.try_iter()? {
            let (counters, mutations) = snapshot_flags(&spec?)?;
            if counters || mutations {
                phased_lki = true;
                break;
            }
        }
        if !phased_lki {
            phased_lki = call(
                py,
                "quorune.library_bottom_result_model",
                "library_bottom_uses_source_power",
                (&effects,),
                None,
            )?
            .is_truthy()?
                || !shared_counter_result_amount(&effects)?.is_none();
        }
        if !phased_lki {
            let marker = attr(
                py,
                "quorune.rules.source_counter_mill_choice",
                "OFFER_FIELD",
            )?;
            let predicates = [
                (
                    "quorune.rules.source_counter_kind_draw",
                    "uses_source_counter_kind_draw",
                ),
                (
                    "quorune.counter_placement_sets",
                    "uses_source_power_combat_counter_set",
                ),
                (
                    "quorune.rules.opponent_event_mana_payment",
                    "uses_opponent_source_power_payment",
                ),
                (
                    "quorune.rules.counter_scaled_annihilator",
                    "uses_counter_scaled_annihilator",
                ),
                (
                    "quorune.rules.source_power_firebending",
                    "uses_source_power_firebending",
                ),
            ];
            'effects: for effect in effects.try_iter()? {
                let effect = effect?;
                if effect.contains(&marker)? {
                    phased_lki = true;
                    break;
                }
                for (module, predicate) in predicates {
                    if call(py, module, predicate, (&effect,), None)?.is_truthy()? {
                        phased_lki = true;
                        break 'effects;
                    }
                }
            }
        }
        for spec in specs.try_iter()? {
            let spec = spec?;
            let origin = role(&spec)?;
            let source = origin == "source_characteristic";
            if !source && !is_target(&origin) && origin != "event_object_characteristic" {
                continue;
            }
            if phase_out && !(phased_lki && source || public_event_mana_value(&spec, &item)?) {
                continue;
            }
            let identity = attr(py, OWNER, "_reference_identity")?.call1((host, &item, &spec))?;
            if identity.is_none() {
                continue;
            }
            let Some(card) = departing.get_item(identity.get_item(0)?)? else {
                continue;
            };
            let zone = if origin == "target_graveyard_mana_value" {
                "graveyard"
            } else {
                "battlefield"
            };
            if !identity.get_item(2)?.eq(zone)?
                || !card.getattr("zone")?.eq(zone)?
                || !card
                    .getattr("logical_object_id")?
                    .eq(identity.get_item(1)?)?
            {
                continue;
            }
            let snapshot = reference_callback(host, &item, &spec, phased_lki)?;
            updates.push((item.clone(), role_key(&origin).to_owned(), snapshot));
        }
    }
    for (item, key, value) in updates {
        item.getattr("context")?
            .call_method1("setdefault", (REFERENCE_CONTEXT, PyDict::new(py)))?
            .set_item(key, value)?;
    }
    Ok(())
}

fn other_cast_mana<'py>(host: &Value<'py>, item: &Value<'py>) -> PyResult<Value<'py>> {
    let py = item.py();
    let state = host.getattr("state")?;
    let kind = item.getattr("kind")?;
    let excluded = if kind.eq("spell_copy")? {
        py.None().into_bound(py)
    } else {
        let card = named_get(&state.getattr("cards")?, &item.getattr("card_object_id")?)?;
        if !kind.eq("spell")? || card.is_none() || !card.getattr("zone")?.eq("stack")? {
            return Err(query_amount_error(
                py,
                "Other-cast mana needs its resolving spell or copy",
            ));
        }
        card.getattr("logical_object_id")?
    };
    let kwargs =
        fields!(py, "player" => item.getattr("controller")?, "excluded_incarnation" => excluded);
    call(
        py,
        "quorune.other_spell_history_model",
        "other_cast_spell_mana_value_this_turn",
        (state,),
        Some(&kwargs),
    )
    .map_err(|error| {
        if error.is_instance_of::<PyValueError>(py) {
            wrap_query_error(py, error, None)
        } else {
            error
        }
    })
}

fn history_amount<'py>(
    host: &Value<'py>,
    item: &Value<'py>,
    fact: &Value<'py>,
) -> PyResult<Value<'py>> {
    let py = host.py();
    let controller = item.getattr("controller")?;
    if fact.eq(attr(
        py,
        "quorune.other_spell_history_model",
        "OTHER_CAST_MANA_VALUE_FACT",
    )?)? {
        return other_cast_mana(host, item);
    }
    let state = host.getattr("state")?;
    let direct = if fact.eq(attr(py, MODEL, "CONTROLLER_DAMAGE_RECEIVED_FACT")?)? {
        Some((
            "quorune.damage_turn_history",
            "committed_damage_to_player_this_turn",
            "Scalar damage history is unavailable",
        ))
    } else if fact.eq(attr(py, HISTORY, "TOKEN_CREATION_FACT")?)? {
        Some((
            "quorune.turn_history",
            "committed_token_count",
            "Scalar committed token-creation history is unavailable",
        ))
    } else {
        None
    };
    if let Some((owner, reader, error)) = direct {
        let amount = call(py, owner, reader, (&state, &controller), None)?;
        if amount.is_none() {
            return Err(query_amount_error(py, error));
        }
        return Ok(amount);
    }
    let history = state.getattr("turn_history")?;
    let turn = state.getattr("turn_sequence")?;
    if history.is_none()
        || !history.getattr("schema_version")?.eq(1)?
        || !history.getattr("turn_sequence")?.eq(&turn)?
    {
        return Err(query_amount_error(py, "Scalar turn history is unavailable"));
    }
    let excess_draws = fact.eq(attr(py, MODEL, "CONTROLLER_EXCESS_DRAWS_FACT")?)?;
    if excess_draws || fact.eq("cards_drawn")? {
        let draws = call(
            py,
            "quorune.drawing.restrictions",
            "drawn_this_turn",
            (host, &controller),
            None,
        )?;
        return if excess_draws {
            draws.call_method1("__sub__", (1,))
        } else {
            Ok(draws)
        };
    }
    let name: String = fact.extract()?;
    let kind = match name.as_str() {
        "life_gained" => "player_gained_life",
        "life_lost" => "player_lost_life",
        "spells_cast" => "spell_cast",
        "permanents_sacrificed" => "permanent_sacrificed",
        "creatures_died" => "creature_died",
        "cards_discarded" => "card_discarded",
        "creatures_entered" => "permanent_entered",
        _ => return Err(PyKeyError::new_err(name)),
    };
    let kwargs = fields!(py, "turn_sequence" => turn, "kind" => kind);
    let events = call(
        py,
        "quorune.turn_history",
        "current_turn_history_events",
        (history,),
        Some(&kwargs),
    )?;
    if name == "creatures_died" {
        return Ok(events.len()?.into_pyobject(py)?.into_any());
    }
    if name == "life_gained" || name == "life_lost" {
        let mut sum = 0i32.into_pyobject(py)?.into_any();
        for event in events.try_iter()? {
            let event = event?;
            if event.getattr("target")?.eq(&controller)? {
                sum = sum.call_method1("__add__", (event.getattr("amount")?,))?
            }
        }
        return Ok(sum);
    }
    let mut total = 0usize;
    for event in events.try_iter()? {
        let event = event?;
        if event.getattr("actor")?.eq(&controller)?
            && (name != "creatures_entered" || event.getattr("types")?.contains("creature")?)
        {
            total += 1;
        }
    }
    Ok(total.into_pyobject(py)?.into_any())
}

fn hand_count_target<'py>(item: &Value<'py>, spec: &Value<'py>) -> PyResult<Value<'py>> {
    let py = item.py();
    let group = spec.getattr("target_group")?;
    let target = if !group.is_none() {
        let context = item.getattr("context")?;
        let fallback = context.call_method1("get", ("target_groups", PyDict::new(py)))?;
        let groups = context.call_method1("get", ("target_groups_current", fallback))?;
        let targets = if map(&groups)? {
            named_get(&groups, &group)?
        } else {
            py.None().into_bound(py)
        };
        if !sequence(&targets) || targets.len()? != 1 || !text(&targets.get_item(0)?)? {
            return Err(query_amount_error(
                py,
                "Scoped hand count requires one current selected player",
            ));
        }
        targets.get_item(0)?
    } else {
        let target = one_target(item)?.ok_or_else(|| {
            query_amount_error(py, "Target hand count requires one selected player")
        })?;
        if !text(&target)? {
            return Err(query_amount_error(
                py,
                "Target hand count requires one selected player",
            ));
        }
        target
    };
    Ok(target)
}

fn current_hand_count(host: &Value<'_>, seat: &Value<'_>) -> PyResult<usize> {
    let player = named_get(&host.getattr("state")?.getattr("players")?, seat)?;
    if !player.is_none() && player.getattr("in_game")?.is_truthy()? {
        let hand = get(&player.getattr("zones")?, "hand")?;
        if hand.is_instance_of::<PyList>() {
            return hand.len();
        }
    }
    Err(query_amount_error(
        host.py(),
        "Target hand count player is unavailable",
    ))
}

fn paid_incarnation(item: &Value<'_>, identity: &Value<'_>, label: &str) -> PyResult<()> {
    let py = item.py();
    let kind = item.getattr("kind")?;
    if !kind.eq("spell")? && !kind.eq("spell_copy")? {
        return Err(query_amount_error(
            py,
            &format!("{label} require their resolving spell or copy"),
        ));
    }
    if kind.eq("spell")? {
        let receipts = get(
            &item.getattr("context")?,
            "fixed_cast_lifecycle_cost_objects",
        )?;
        let mut matches = 0;
        if sequence(&receipts) {
            for receipt in receipts.try_iter()? {
                let receipt = receipt?;
                if map(&receipt)? && get(&receipt, "logical_object_id")?.eq(identity)? {
                    matches += 1
                }
            }
        }
        if matches != 1 {
            return Err(query_amount_error(
                py,
                &format!("{label} changed their cost incarnation"),
            ));
        }
    }
    Ok(())
}

fn paid_snapshot<'py>(item: &Value<'py>, class: &str, context_key: &str) -> PyResult<Value<'py>> {
    let py = item.py();
    let key: String = attr(py, MODEL, context_key)?.extract()?;
    attr(py, MODEL, class)?.call_method1("from_dict", (get(&item.getattr("context")?, &key)?,))
}

fn paid_creature_stat<'py>(item: &Value<'py>, characteristic: &Value<'py>) -> PyResult<Value<'py>> {
    let paid = paid_snapshot(
        item,
        "PaidCreatureStatSnapshot",
        "PAID_SACRIFICE_STAT_CONTEXT",
    )?;
    paid_incarnation(
        item,
        &paid.getattr("logical_object_id")?,
        "Paid creature stats",
    )?;
    paid.getattr(characteristic.extract::<&str>()?)
}

fn paid_sacrifice_condition(value: &Value<'_>, item: &Value<'_>) -> PyResult<bool> {
    let py = value.py();
    let owner = "quorune.paid_sacrifice_conditions";
    let condition = call(
        py,
        owner,
        "paid_sacrifice_condition_from_reference",
        (value,),
        None,
    )?;
    if call(
        py,
        owner,
        "is_activation_paid_creature_reference",
        (value,),
        None,
    )?
    .is_truthy()?
    {
        let paid = "quorune.activation_paid_characteristic_model";
        if condition
            .getattr("kind")?
            .eq(attr(py, owner, "PAID_SUSPECTED_CONDITION_KIND")?)?
        {
            return call(
                py,
                paid,
                "resolve_activation_paid_creature_suspected",
                (item,),
                None,
            )?
            .extract();
        }
        return condition
            .call_method1(
                "matches",
                (call(
                    py,
                    paid,
                    "resolve_activation_paid_creature_characteristics",
                    (item,),
                    None,
                )?,),
            )?
            .extract();
    }
    let key: String = attr(py, owner, "PAID_SACRIFICE_CHARACTERISTICS_CONTEXT")?.extract()?;
    let paid = attr(py, owner, "PaidSacrificeCharacteristics")?
        .call_method1("from_dict", (get(&item.getattr("context")?, &key)?,))?;
    paid_incarnation(
        item,
        &paid.getattr("logical_object_id")?,
        "Paid sacrifice characteristics",
    )?;
    condition.call_method1("matches", (paid,))?.extract()
}

fn paid_mana_value<'py>(item: &Value<'py>) -> PyResult<Value<'py>> {
    let py = item.py();
    let context = item.getattr("context")?;
    if item.getattr("kind")?.eq("activated_ability")? {
        let field: String = attr(
            py,
            "quorune.rules.activation.paid_characteristic_price",
            "PAID_ENCHANTMENT_MANA_VALUE_CONTEXT",
        )?
        .extract()?;
        let fact = get(&context, &field)?;
        let objects = context.call_method1("get", ("cost_object_snapshots", PyTuple::empty(py)))?;
        if !map(&fact)?
            || !exact_fields(
                &fact,
                &["program", "source_logical", "paid_object_id", "snapshot"],
            )?
            || !fact
                .get_item("program")?
                .eq(item.getattr("semantic_key")?)?
            || !fact
                .get_item("source_logical")?
                .eq(get(&context, "source_logical_object_id")?)?
            || objects.len()? != 1
            || !get(&objects.get_item(0)?, "object_id")?.eq(fact.get_item("paid_object_id")?)?
        {
            return Err(query_amount_error(
                py,
                "Paid enchantment mana value requires the verified activation and sacrifice",
            ));
        }
        return attr(py, MODEL, "PaidSacrificeManaValueSnapshot")?
            .call_method1("from_dict", (fact.get_item("snapshot")?,))?
            .getattr("mana_value");
    }
    let paid = paid_snapshot(
        item,
        "PaidSacrificeManaValueSnapshot",
        "PAID_SACRIFICE_MANA_VALUE_CONTEXT",
    )?;
    paid_incarnation(
        item,
        &paid.getattr("logical_object_id")?,
        "Paid sacrifice mana-value facts",
    )?;
    paid.getattr("mana_value")
}

fn paid_revealed_amount<'py>(
    host: &Value<'py>,
    item: &Value<'py>,
    characteristic: &Value<'py>,
) -> PyResult<Value<'py>> {
    let paid = paid_snapshot(
        item,
        "PaidRevealedCreatureSnapshot",
        "PAID_REVEALED_CREATURE_CONTEXT",
    )?;
    let same = item.getattr("ref")?.eq(paid.getattr("stack_ref")?)?;
    let kind = item.getattr("kind")?;
    if !(same && kind.eq("spell")? || !same && kind.eq("spell_copy")?) {
        return Err(query_amount_error(
            item.py(),
            "Paid reveal characteristics require the committed spell or its copy",
        ));
    }
    let paid = call(
        item.py(),
        "quorune.rules.casting.reveal_costs",
        "current_paid_reveal",
        (host, &paid),
        None,
    )?;
    paid.getattr(characteristic.extract::<&str>()?)
}

fn reflexive_power<'py>(item: &Value<'py>, spec: &Value<'py>) -> PyResult<Value<'py>> {
    let py = item.py();
    let context = item.getattr("context")?;
    if !item.getattr("kind")?.eq("triggered_ability")?
        || !get(&context, "event")?.eq("trigger.reflexive")?
        || !get(&context, "reflexive_parent")?.is_truthy()?
    {
        return Err(query_amount_error(
            py,
            "Reflexive paid power requires its triggered consequence",
        ));
    }
    let owner = "quorune.reflexive_trigger_model";
    let key: String = attr(py, owner, "REFLEXIVE_PAID_CREATURE_CONTEXT")?.extract()?;
    let paid = attr(py, owner, "ReflexivePaidCreatureSnapshot")?
        .call_method1("from_dict", (get(&context, &key)?,))?;
    let power = paid.getattr("stats")?.getattr("power")?;
    if paid
        .getattr("subtypes")?
        .contains(spec.getattr("double_for_subtype")?)?
    {
        return power.call_method1("__mul__", (2,));
    }
    Ok(power)
}

fn sacrificed_counter_total<'py>(
    host: &Value<'py>,
    item: &Value<'py>,
    reference: &Value<'py>,
    counters: &Value<'py>,
) -> PyResult<Value<'py>> {
    let py = host.py();
    let original = get(&item.getattr("context")?, "source_logical_object_id")?;
    let source_id = item.getattr("source_object_id")?;
    let source = named_get(&host.getattr("state")?.getattr("cards")?, &source_id)?;
    let kind = item.getattr("kind")?;
    if (!kind.eq("activated_ability")? && !kind.eq("activated_ability_copy")?)
        || !text(&original)?
        || !reference.get_item("zone")?.eq("battlefield")?
        || !reference.get_item("logical_object_id")?.eq(&original)?
        || !reference.get_item("object_id")?.eq(source_id)?
        || (!source.is_none()
            && source.getattr("logical_object_id")?.eq(original)?
            && source.getattr("zone")?.eq("battlefield")?)
    {
        return Err(query_amount_error(
            py,
            "Counter total requires the sacrificed source's original battlefield incarnation",
        ));
    }
    let owner = "quorune.counter_snapshot";
    match call(py, owner, "permanent_counter_total", (counters,), None) {
        Ok(value) => Ok(value),
        Err(error) if error.matches(py, attr(py, owner, "CounterSnapshotError")?)? => {
            Err(wrap_query_error(py, error, None))
        }
        Err(error) => Err(error),
    }
}

fn public_aggregate<'py>(
    host: &Value<'py>,
    item: &Value<'py>,
    spec: &Value<'py>,
) -> PyResult<Value<'py>> {
    let py = item.py();
    let aggregate = spec.getattr("aggregate")?;
    let excluded = if aggregate.getattr("excludes_source")?.is_truthy()? {
        call(
            py,
            "quorune.continuous_effect_model",
            "ContinuousObjectIdentity",
            (
                item.getattr("source_object_id")?,
                get(&item.getattr("context")?, "source_logical_object_id")?,
            ),
            None,
        )?
    } else {
        py.None().into_bound(py)
    };
    let kwargs = fields!(py, "excluded_source" => excluded);
    call(
        py,
        "quorune.public_characteristic_aggregates",
        "current_public_characteristic_aggregate",
        (host, item.getattr("controller")?, aggregate),
        Some(&kwargs),
    )
    .map_err(|error| {
        if error.is_instance_of::<PyValueError>(py) {
            wrap_query_error(py, error, None)
        } else {
            error
        }
    })
}

fn reference_amount<'py>(
    host: &Value<'py>,
    item: &Value<'py>,
    wire: &Value<'py>,
    spec: &Value<'py>,
    mut phased_lki: bool,
) -> PyResult<Value<'py>> {
    let py = host.py();
    let (reads_counters, reads_mutations) = snapshot_flags(spec)?;
    let version: u8 = spec.getattr("schema_version")?.extract()?;
    if reads_mutations {
        let value = get(
            &reference_callback(host, item, spec, true)?,
            "mutation_count",
        )?;
        if !whole(&value) || value.lt(0)? {
            return Err(query_amount_error(
                py,
                "The original source mutation count is unavailable or malformed",
            ));
        }
        return Ok(value);
    }
    if reads_counters && !spec.getattr("binding_id")?.is_none() {
        let semantic = item.getattr("semantic_key")?;
        if semantic.is_truthy()? {
            let program = named_get(&host.getattr("semantics")?, &semantic)?;
            if !program.is_none()
                && shared_counter_result_amount(&program.getattr("effects")?)?.eq(wire)?
            {
                phased_lki = true;
            }
        }
    }
    let reference = reference_callback(host, item, spec, phased_lki || reads_counters)?;
    let characteristic = spec.getattr("characteristic")?;
    let mut amount = if reads_counters {
        let counters = get(&reference, "counters")?;
        let error = || {
            query_amount_error(
                py,
                "Scalar source counter snapshot is unavailable or malformed",
            )
        };
        if !map(&counters)? {
            return Err(error());
        }
        let normalized = (version == 18).then(|| PySet::empty(py)).transpose()?;
        for row in counters.call_method0("items")?.try_iter()? {
            let row = row?;
            let count = row.get_item(1)?;
            if !whole(&count) || count.lt(0)? {
                return Err(error());
            }
            if let Some(kinds) = &normalized {
                if count.gt(0)? {
                    kinds.add(call(
                        py,
                        "quorune.counter_names",
                        "normalized_counter_name",
                        (row.get_item(0)?,),
                        None,
                    )?)?;
                }
            }
        }
        if let Some(kinds) = normalized {
            kinds.len().into_pyobject(py)?.into_any()
        } else if version == 21 {
            sacrificed_counter_total(host, item, &reference, &counters)?
        } else {
            counters.call_method1("get", (spec.getattr("counter_name")?, 0))?
        }
    } else {
        named_get(&reference, &characteristic)?
    };
    if characteristic.eq("mana_value")?
        && amount.get_type().is(&py.get_type::<PyFloat>())
        && amount.call_method0("is_integer")?.is_truthy()?
    {
        amount = call(py, "builtins", "int", (amount,), None)?;
    }
    Ok(amount)
}

fn evaluate_amount<'py>(
    host: &Value<'py>,
    wire: &Value<'py>,
    item: &Value<'py>,
    spec: &Value<'py>,
    origin: &str,
    event_facts: &Value<'py>,
    hand_target: &Value<'py>,
    phased_lki: bool,
) -> PyResult<Value<'py>> {
    let py = item.py();
    let characteristic = spec.getattr("characteristic")?;
    match origin {
        "paid_activation_creature_stat" => call(
            py,
            "quorune.activation_paid_characteristic_model",
            "resolve_activation_paid_creature_stat",
            (item, characteristic),
            None,
        ),
        "paid_sacrifice_creature_stat" => call(
            py,
            OWNER,
            "_paid_creature_stat_amount",
            (item, characteristic),
            None,
        ),
        "paid_sacrifice_mana_value" => call(py, OWNER, "_paid_sacrifice_mana_value", (item,), None),
        "paid_revealed_creature_characteristic" => {
            paid_revealed_amount(host, item, &characteristic)
        }
        "reflexive_paid_creature_stat" => reflexive_power(item, spec),
        "committed_cast_spell_mana_value" => event_facts.get_item("mana_value"),
        "cast_mana_color_count" => call(
            py,
            "quorune.mana_spent_amounts",
            "resolve_spent_mana_color_amount",
            (item,),
            None,
        ),
        "multikicker_count" => call(
            py,
            "quorune.multikicker_result_amounts",
            "resolve_multikicker_amount",
            (spec, item),
            None,
        ),
        "target_opponent_hand_excess" => {
            let controller = item.getattr("controller")?;
            if controller.eq(hand_target)? {
                return Err(query_amount_error(
                    py,
                    "Hand difference requires an opponent",
                ));
            }
            let opposing = current_hand_count(host, hand_target)?;
            let own = current_hand_count(host, &controller)?;
            Ok(opposing.saturating_sub(own).into_pyobject(py)?.into_any())
        }
        "target_player_hand_count" => call(
            py,
            OWNER,
            "_current_target_hand_count",
            (host, hand_target),
            None,
        ),
        "upkeep_participant_hand_difference" => call(
            py,
            "quorune.rules.upkeep_hand_differences",
            "resolve_upkeep_hand_difference",
            (host, item, spec.getattr("hand_difference")?),
            None,
        ),
        "committed_event_amount" => {
            let context = context_origin(&item.getattr("context")?)?;
            if map(&context)? {
                get(&context, "amount")
            } else {
                Ok(py.None().into_bound(py))
            }
        }
        "committed_cast_spell_x_value" => {
            let context = item.getattr("context")?;
            let value = context.call_method1("get", ("committed_cast_spell_x_value",))?;
            if whole(&value) {
                Ok(value)
            } else {
                Ok(py.None().into_bound(py))
            }
        }
        "public_characteristic_aggregate" => public_aggregate(host, item, spec),
        "controller_commander_cast_count" => call(
            py,
            "quorune.commander_cast_counts",
            "controller_commander_cast_count",
            (host.getattr("state")?, item.getattr("controller")?),
            None,
        ),
        "controller_speed" => {
            let player = named_get(
                &host.getattr("state")?.getattr("players")?,
                &item.getattr("controller")?,
            )?;
            let speed = call(
                py,
                "quorune.rules.player_speed_model",
                "player_speed",
                (player,),
                None,
            )?;
            if speed.is_none() {
                Ok(0i32.into_pyobject(py)?.into_any())
            } else {
                Ok(speed)
            }
        }
        "public_turn_history" => history_amount(host, item, &spec.getattr("history_fact")?),
        "public_turn_history_count" => call(
            py,
            HISTORY,
            "public_history_query_value",
            (
                host.getattr("state")?,
                item.getattr("controller")?,
                spec.getattr("history_count")?,
            ),
            None,
        ),
        _ => reference_amount(host, item, wire, spec, phased_lki),
    }
}

fn resolve_amount<'py>(
    host: &Value<'py>,
    wire: &Value<'py>,
    item: &Value<'py>,
    phased_lki: bool,
) -> PyResult<Value<'py>> {
    let py = item.py();
    let spec = scalar_from_wire(wire)?;
    let origin = role(&spec)?;
    let event_facts = if origin == "committed_cast_spell_mana_value" {
        call(
            py,
            "quorune.cast_event_amounts",
            "committed_cast_mana_value_facts",
            (item,),
            None,
        )?
    } else {
        py.None().into_bound(py)
    };
    let binding = spec.getattr("binding_id")?;
    const DECLARATIONS: &str = "declared_scalar_amounts";
    // Only an absent key permits a new read. A persisted null cannot be
    // recaptured from a different game state on resume.
    let declaration = if binding.is_truthy()? {
        let context = item.getattr("context")?;
        if !context.is_instance_of::<PyDict>() {
            return Err(query_amount_error(
                py,
                "Scalar declaration context is malformed",
            ));
        }
        let cache = context.call_method1("get", (DECLARATIONS, PyDict::new(py)))?;
        Some((context, cache))
    } else {
        None
    };
    let identity = fields!(py, "controller" => item.getattr("controller")?);
    identity.call_method1("update", (spec.getattr("producer_identity")?,))?;
    if !event_facts.is_none() {
        identity.set_item("cast_spell", &event_facts)?
    }
    let hand_target = if matches!(
        origin.as_str(),
        "target_player_hand_count" | "target_opponent_hand_excess"
    ) {
        hand_count_target(item, &spec)?
    } else {
        py.None().into_bound(py)
    };
    if !hand_target.is_none() {
        identity.set_item("target_player", &hand_target)?
    }
    let coefficient = spec.getattr("coefficient")?;
    if let Some((_, cache)) = &declaration {
        if !cache.is_instance_of::<PyDict>() {
            return Err(query_amount_error(
                py,
                "Scalar declaration cache is malformed",
            ));
        }
        if cache.contains(&binding)? {
            let previous = cache.get_item(&binding)?;
            let changed = || query_amount_error(py, "Scalar declaration changed identity or value");
            if !map(&previous)?
                || !exact_fields(&previous, &["identity", "value"])?
                || !previous.get_item("identity")?.eq(&identity)?
            {
                return Err(changed());
            }
            let amount = previous.get_item("value")?;
            if !whole(&amount) || amount.lt(0)? {
                return Err(changed());
            }
            // Unlike a live characteristic, this magnitude is also part of
            // the committed event. Dict equality equates true and 1.0 to 1.
            if !event_facts.is_none() {
                let cast = previous.get_item("identity")?.get_item("cast_spell")?;
                if !whole(&cast.get_item("mana_value")?)
                    || !amount.eq(event_facts.get_item("mana_value")?)?
                {
                    return Err(changed());
                }
            }
            return coefficient.call_method1("__mul__", (amount,));
        }
    }
    if origin == "paid_activation_damage_mana_value" {
        let paid = call(
            py,
            "quorune.rules.activation.paid_mana_value_damage",
            "resolve_paid_damage_mana_value",
            (item, spec.getattr("offset")?),
            None,
        )?;
        return call(py, "operator", "add", (paid, spec.getattr("offset")?), None);
    }
    let amount = evaluate_amount(
        host,
        wire,
        item,
        &spec,
        &origin,
        &event_facts,
        &hand_target,
        phased_lki,
    )?;
    if !whole(&amount) {
        return Err(query_amount_error(
            py,
            "Scalar information is unavailable or malformed",
        ));
    }
    let amount = if amount.lt(0)? {
        if origin == "target_graveyard_mana_value" {
            return Err(query_amount_error(
                py,
                "Intrinsic graveyard mana value cannot be negative",
            ));
        }
        0i32.into_pyobject(py)?.into_any()
    } else {
        amount
    };
    // Failed reads and invalid coefficients must not leave a declaration.
    let result = coefficient.call_method1("__mul__", (&amount,))?;
    if let Some((context, pending)) = declaration {
        let cache = context.call_method1("setdefault", (DECLARATIONS, pending))?;
        cache.set_item(
            binding,
            fields!(py, "identity" => identity, "value" => &amount),
        )?
    }
    Ok(result)
}

#[pyclass]
pub(crate) struct ScalarAmountRuntime;

#[pymethods]
impl ScalarAmountRuntime {
    #[staticmethod]
    fn other_creature_toughness_maximum_text(text: &str) -> bool {
        text.eq_ignore_ascii_case("the greatest toughness among other creatures you control")
    }

    #[staticmethod]
    fn snapshot<'py>(
        host: &Value<'py>,
        card: &Value<'py>,
        characteristics: &Value<'py>,
        include_counters: bool,
        include_mutations: bool,
        requested_characteristic: &Value<'py>,
    ) -> PyResult<Bound<'py, PyDict>> {
        snapshot(
            host,
            card,
            characteristics,
            include_counters,
            include_mutations,
            requested_characteristic,
        )
    }

    #[staticmethod]
    fn scalar_source_context<'py>(
        host: &Value<'py>,
        source: &Value<'py>,
        effects: &Value<'py>,
        characteristics: &Value<'py>,
    ) -> PyResult<Bound<'py, PyDict>> {
        let py = host.py();
        let specs = call(py, MODEL, "scalar_amount_specs", (effects,), None)?;
        let mut has_source = false;
        let (mut counters, mut mutations) = (false, false);
        for spec in specs.try_iter()? {
            let spec = spec?;
            has_source |= role(&spec)? == "source_characteristic";
            let (read_counters, read_mutations) = snapshot_flags(&spec)?;
            counters |= read_counters;
            mutations |= read_mutations;
        }
        let output = PyDict::new(py);
        if has_source {
            let kwargs = fields!(py, "characteristics" => characteristics, "include_counters" => counters, "include_mutations" => mutations);
            let initial = snapshot_callback(host, source, &kwargs)?;
            output.set_item(REFERENCE_CONTEXT, fields!(py, "source" => initial))?;
        }
        Ok(output)
    }

    #[staticmethod]
    fn reference<'py>(
        host: &Value<'py>,
        item: &Value<'py>,
        spec: &Value<'py>,
        use_phased_source_lki: bool,
    ) -> PyResult<Value<'py>> {
        resolve_reference(host, item, spec, use_phased_source_lki)
    }

    #[staticmethod]
    fn reference_identity<'py>(
        host: &Value<'py>,
        item: &Value<'py>,
        spec: &Value<'py>,
    ) -> PyResult<Value<'py>> {
        reference_identity(host, item, spec)
    }

    #[staticmethod]
    fn pin_scalar_characteristic_departures(
        host: &Value<'_>,
        cards: &Value<'_>,
        error_type: &Value<'_>,
        phase_out: bool,
    ) -> PyResult<()> {
        let py = host.py();
        match scalar_refs_for_departure(host, cards, phase_out) {
            Err(error)
                if error.is_instance_of::<PyKeyError>(py)
                    || error.is_instance_of::<PyTypeError>(py)
                    || error.is_instance_of::<PyValueError>(py) =>
            {
                let reason = error.value(py).str()?;
                let wrapped = PyErr::from_value(error_type.call1((reason,))?);
                wrapped.set_cause(py, Some(error));
                Err(wrapped)
            }
            result => result,
        }
    }

    #[staticmethod]
    fn library_bottom_source_power<'py>(
        host: &Value<'py>,
        item: &Value<'py>,
    ) -> PyResult<Value<'py>> {
        let py = host.py();
        let source = attr(
            py,
            "quorune.library_bottom_result_model",
            "LIBRARY_BOTTOM_SOURCE_POWER",
        )?;
        let power = reference_callback(host, item, &source, true)?.get_item("power")?;
        if whole(&power) {
            Ok(power)
        } else {
            Ok(0i32.into_pyobject(py)?.into_any())
        }
    }

    #[staticmethod]
    fn paid_creature_stat_amount<'py>(
        item: &Value<'py>,
        characteristic: &Value<'py>,
    ) -> PyResult<Value<'py>> {
        paid_creature_stat(item, characteristic)
    }

    #[staticmethod]
    fn paid_sacrifice_mana_value<'py>(item: &Value<'py>) -> PyResult<Value<'py>> {
        paid_mana_value(item)
    }

    #[staticmethod]
    fn resolve_paid_sacrifice_condition(value: &Value<'_>, item: &Value<'_>) -> PyResult<bool> {
        paid_sacrifice_condition(value, item)
    }

    #[staticmethod]
    fn reflexive_paid_creature_power<'py>(
        item: &Value<'py>,
        spec: &Value<'py>,
    ) -> PyResult<Value<'py>> {
        reflexive_power(item, spec)
    }

    #[staticmethod]
    fn current_target_hand_count(host: &Value<'_>, seat: &Value<'_>) -> PyResult<usize> {
        current_hand_count(host, seat)
    }

    #[staticmethod]
    fn resolve_scalar_effect_amount<'py>(
        host: &Value<'py>,
        wire: &Value<'py>,
        item: &Value<'py>,
        use_phased_source_lki: bool,
    ) -> PyResult<Value<'py>> {
        resolve_amount(host, wire, item, use_phased_source_lki)
    }
}
