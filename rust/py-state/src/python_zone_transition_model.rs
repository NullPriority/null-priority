use pyo3::prelude::*;
use pyo3::types::{PyDict, PyInt, PyList, PyString, PyTuple};

use np_python_bridge::python_scalar_bridge::{
    Value, attr, call, dict_copy, exact_int, fields, get, map, string, truth, tuple, values,
};

fn linked_return_suffix(effects: &Value<'_>, schema: &Value<'_>) -> PyResult<bool> {
    if effects.len()? != 3 || !map(schema)? {
        return Ok(false);
    }
    let py = effects.py();
    let first = effects.get_item(0)?;
    let suffix = effects.get_item(2)?;
    if !map(&first)? || !map(&suffix)? || !get(&first, "op")?.eq("linked_exile_return")? {
        return Ok(false);
    }
    let owner = "quorune.replacement.immutable";
    let schema = call(py, owner, "thaw_value", (schema,), None)?;
    let spec = call(py, owner, "thaw_value", (get(&first, "spec")?,), None)?;
    let battlefield = fields!(py,"zones"=>PyList::new(py,["battlefield"])?,
        "categories"=>PyList::new(py,["permanent"])?);

    let model = "quorune.linked_exile_return_model";
    if get(&suffix, "op")?.eq("create_token")? {
        battlefield.set_item("controller_relation", "you")?;
        battlefield.set_item("count", 1)?;
        battlefield.set_item("types_any", PyList::new(py, ["creature"])?)?;
        let immediate =
            call(py, model, "LinkedExileReturnSpec", (), None)?.call_method0("to_dict")?;
        return Ok(exact_int(&get(&schema, "count")?, 1)?
            && schema.eq(battlefield)?
            && spec.eq(immediate)?);
    }

    if !suffix.eq(fields!(py,"op"=>"life","player"=>"$controller","delta"=>2))? {
        return Ok(false);
    }
    battlefield.set_item("controller_relation", "opponent")?;
    let creature = dict_copy(battlefield.as_any())?;
    creature.set_item("count", 1)?;
    creature.set_item("types_any", PyList::new(py, ["creature"])?)?;
    battlefield.set_item("up_to", 1)?;
    battlefield.set_item("types_none", PyList::new(py, ["land"])?)?;
    let departure = call(
        py,
        model,
        "LinkedExileReturnSpec",
        (),
        Some(&fields!(py,"timing"=>"source_departure","schema_version"=>2)),
    )?
    .call_method0("to_dict")?;
    Ok(
        ((exact_int(&get(&schema, "count")?, 1)? && schema.eq(creature)?)
            || (exact_int(&get(&schema, "up_to")?, 1)? && schema.eq(battlefield)?))
            && spec.eq(departure)?,
    )
}

fn rule_error(py: Python<'_>, message: &str) -> PyErr {
    match attr(py, "quorune.errors", "GameRuleError").and_then(|kind| kind.call1((message,))) {
        Ok(instance) => PyErr::from_value(instance),
        Err(error) => error,
    }
}

fn active_entry<'py>(
    host: &Value<'py>,
    card: &Value<'py>,
    dest: &str,
    player: &Value<'py>,
) -> PyResult<Value<'py>> {
    let py = host.py();
    if player.is_none() || !entry_player_enabled(host)? {
        return Ok(py.None().into_bound(py));
    }
    if card.getattr("zone")?.eq("battlefield")?
        || dest != "battlefield"
        || !player.get_type().is(&py.get_type::<PyString>())
        || !host.getattr("active_seats")?.contains(player)?
    {
        return Err(rule_error(
            py,
            "Putting-player authority requires a battlefield entry and an active player",
        ));
    }
    Ok(player.clone())
}

fn entry_player_enabled(host: &Value<'_>) -> PyResult<bool> {
    let state = host.getattr("state")?;
    let flag = call(
        host.py(),
        "builtins",
        "getattr",
        (state, "battlefield_entry_player_version", host.py().None()),
        None,
    )?;
    Ok(!flag.is_none())
}

fn sacrifice_prohibited(state: &Value<'_>, card: &Value<'_>, kind: &Value<'_>) -> PyResult<bool> {
    let sacrifice = attr(
        state.py(),
        "quorune.zone_trigger_events",
        "ZoneTransitionKind",
    )?
    .getattr("SACRIFICE")?;
    if !sacrifice.is(kind) {
        return Ok(false);
    }
    truth(&call(
        state.py(),
        "quorune.sacrifice_prohibition_model",
        "sacrifice_is_prohibited",
        (state, card),
        None,
    )?)
}

fn changes_with_ids<'py>(changes: &Value<'py>) -> PyResult<Vec<(Value<'py>, Value<'py>)>> {
    changes
        .try_iter()?
        .map(|change| {
            let change = change?;
            Ok((change.get_item(0)?, change.get_item(1)?))
        })
        .collect()
}

fn entry_copy<'py>(
    host: &Value<'py>,
    card: &Value<'py>,
    prior: &Value<'py>,
) -> PyResult<Value<'py>> {
    let py = host.py();
    if !truth(&call(
        py,
        "quorune.rules.linked_death_token_copy",
        "retains_death_copy_candidate",
        (host, card, prior),
        None,
    )?)? {
        return Ok(py.None().into_bound(py));
    }
    call(
        py,
        "quorune.token_creation_identity",
        "token_copy_snapshot",
        (host, card),
        None,
    )
}

fn resolving_spell_suspend_source(text: &str) -> Option<(&'static str, String)> {
    const BODY_PREFIXES: [(&str, &str); 3] = [
        (
            "opponent_hand_red",
            concat!(
                "add {r} for each card in target opponent's hand. ",
                "until end of turn, you don't lose this mana as steps and phases end. exile ",
            ),
        ),
        ("draw_two", "draw two cards. exile "),
        (
            "destroy_opponent_creature",
            "destroy target creature an opponent controls. that player loses 3 life. exile ",
        ),
    ];
    let text = text.split_whitespace().collect::<Vec<_>>().join(" ");
    let lower = text.to_ascii_lowercase();
    let body = lower.strip_suffix(" with three time counters on it.")?;
    let (kind, prefix) = BODY_PREFIXES
        .into_iter()
        .find(|(_, prefix)| body.starts_with(*prefix))?;
    let source = text.get(prefix.len()..body.len())?;
    (!source.is_empty()).then(|| (kind, source.to_owned()))
}

#[pyclass(module = "_np_rules_native")]
pub struct ZoneTransitionModel;

#[pymethods]
impl ZoneTransitionModel {
    #[staticmethod]
    fn linked_return_suffix(effects: &Value<'_>, schema: &Value<'_>) -> PyResult<bool> {
        linked_return_suffix(effects, schema)
    }

    #[staticmethod]
    fn draw_then_suspend_source(text: &str) -> Option<String> {
        let (kind, source) = resolving_spell_suspend_source(text)?;
        (kind == "draw_two").then_some(source)
    }

    #[staticmethod]
    fn self_suspend_source(text: &str) -> Option<(&'static str, String)> {
        resolving_spell_suspend_source(text)
    }

    #[staticmethod]
    fn self_suspend_physical_source(kind: &str, object_kind: &str, zone: &str) -> bool {
        kind == "spell" && object_kind == "card" && zone == "stack"
    }

    #[staticmethod]
    fn island_toughness_return_text(text: &str) -> bool {
        text.split_whitespace()
            .collect::<Vec<_>>()
            .join(" ")
            .replace('’', "'")
            .eq_ignore_ascii_case(concat!(
                "return each creature your opponents control with toughness x or less to its ",
                "owner's hand, where x is the number of islands you control."
            ))
    }

    #[staticmethod]
    fn modal_controlled_airbend_text(material: &str) -> bool {
        material
            .split_whitespace()
            .collect::<Vec<_>>()
            .join(" ")
            .eq_ignore_ascii_case("airbend target creature you control.")
    }

    #[staticmethod]
    fn sacrifice_is_prohibited(
        state: &Value<'_>,
        card: &Value<'_>,
        kind: &Value<'_>,
    ) -> PyResult<bool> {
        sacrifice_prohibited(state, card, kind)
    }

    #[staticmethod]
    fn filter_prohibited<'py>(
        state: &Value<'py>,
        changes: &Value<'py>,
        kinds: &Value<'py>,
    ) -> PyResult<Value<'py>> {
        let py = state.py();
        if !truth(kinds)? {
            return tuple(py, &[changes.clone(), kinds.clone()]);
        }
        let cards = state.getattr("cards")?;
        let blocked = PyDict::new(py);
        let rows = changes_with_ids(changes)?;
        for (id, _) in &rows {
            if cards.contains(id)?
                && sacrifice_prohibited(
                    state,
                    &cards.get_item(id)?,
                    &kinds.call_method1("get", (id,))?,
                )?
            {
                blocked.set_item(id, true)?;
            }
        }
        if blocked.is_empty() {
            return tuple(py, &[changes.clone(), kinds.clone()]);
        }
        let kept = PyList::empty(py);
        for (id, dest) in rows {
            if !blocked.contains(&id)? {
                kept.append(tuple(py, &[id, dest])?)?;
            }
        }
        let filtered = PyDict::new(py);
        for row in kinds.call_method0("items")?.try_iter()? {
            let row = row?;
            let key = row.get_item(0)?;
            if !blocked.contains(&key)? {
                filtered.set_item(key, row.get_item(1)?)?;
            }
        }
        tuple(py, &[kept.into_any(), filtered.into_any()])
    }

    #[staticmethod]
    fn validate_controllers(
        changes: &Value<'_>,
        controllers: &Value<'_>,
        auras: &Value<'_>,
        active: &Value<'_>,
    ) -> PyResult<()> {
        let py = changes.py();
        let ids = PyDict::new(py);
        for (id, _) in changes_with_ids(changes)? {
            ids.set_item(id, true)?;
        }
        let valid = |rows: &Value<'_>, aura: bool| -> PyResult<bool> {
            for row in rows.call_method0("items")?.try_iter()? {
                let row = row?;
                let seat = row.get_item(1)?;
                if !ids.contains(row.get_item(0)?)?
                    || !seat.get_type().is(&py.get_type::<PyString>())
                {
                    return Ok(false);
                }
                if (aura && !truth(&seat)?) || (!aura && !active.contains(&seat)?) {
                    return Ok(false);
                }
            }
            Ok(true)
        };
        if !valid(controllers, false)? {
            return Err(rule_error(
                py,
                "Simultaneous zone-move destination controllers are invalid",
            ));
        }
        if !valid(auras, true)? {
            return Err(rule_error(
                py,
                "Simultaneous Aura entry selections are invalid",
            ));
        }
        Ok(())
    }

    #[staticmethod]
    fn library_position<'py>(prepared: &Value<'py>, position: &Value<'py>) -> PyResult<Value<'py>> {
        let py = prepared.py();
        let shuffle = attr(
            py,
            "quorune.self_graveyard_exile_model",
            "SELF_GRAVEYARD_SHUFFLE_RESULT",
        )?;
        if prepared.getattr("destination")?.eq("library")?
            && prepared
                .getattr("event")?
                .getattr("payload")?
                .contains(shuffle)?
        {
            return Ok(string(py, "bottom"));
        }
        Ok(position.clone())
    }

    #[staticmethod]
    fn library_index<'py>(size: &Value<'py>, position: &Value<'py>) -> PyResult<Value<'py>> {
        let py = size.py();
        if position.eq("top")? {
            return Ok(size.clone());
        }
        let zero = call(py, "builtins", "int", (0,), None)?;
        if position.eq("bottom")? {
            return Ok(zero);
        }
        if position.is_instance_of::<PyInt>() {
            let index = call(
                py,
                "operator",
                "add",
                (call(py, "operator", "sub", (size, position), None)?, 1),
                None,
            )?;
            return call(py, "builtins", "max", (zero, index), None);
        }
        Err(rule_error(py, "Validated library position is required"))
    }

    #[staticmethod]
    fn entry_player<'py>(
        host: &Value<'py>,
        card: &Value<'py>,
        destination: &str,
        player: &Value<'py>,
    ) -> PyResult<Value<'py>> {
        active_entry(host, card, destination, player)
    }

    #[staticmethod]
    fn batch_entry_players<'py>(
        host: &Value<'py>,
        changes: &Value<'py>,
        players: &Value<'py>,
    ) -> PyResult<Value<'py>> {
        let py = host.py();
        let selected = PyDict::new(py);
        if players.is_none() || !entry_player_enabled(host)? {
            return Ok(selected.into_any());
        }
        let entering = PyDict::new(py);
        for (id, destination) in changes_with_ids(changes)? {
            if destination.eq("battlefield")? {
                entering.set_item(id, true)?;
            }
        }
        let invalid = || {
            rule_error(
                py,
                "Putting players must be seats keyed by requested battlefield entries",
            )
        };
        if !map(players)? {
            return Err(invalid());
        }
        let players = dict_copy(players)?;
        for (key, player) in players.iter() {
            if !entering.contains(&key)? || !player.get_type().is(&py.get_type::<PyString>()) {
                return Err(invalid());
            }
        }
        let cards = host.getattr("state")?.getattr("cards")?;
        for (key, player) in players.iter() {
            selected.set_item(
                &key,
                active_entry(host, &cards.get_item(&key)?, "battlefield", &player)?,
            )?;
        }
        Ok(selected.into_any())
    }

    #[staticmethod]
    fn capture<'py>(
        host: &Value<'py>,
        card: &Value<'py>,
        sources: &Value<'py>,
        player: &Value<'py>,
    ) -> PyResult<Value<'py>> {
        let py = host.py();
        let zone = card.getattr("zone")?;
        let state = host.getattr("state")?;
        let cards = state.getattr("cards")?;
        let returns = if zone.eq("battlefield")? {
            call(
                py,
                "quorune.conditional_exile_model",
                "source_conditional_bindings",
                (card,),
                None,
            )?
        } else {
            tuple(py, &[])?
        };
        let prior = call(
            py,
            "quorune.rules.permanent_event_state",
            "current_zone_event_characteristics",
            (host, card),
            None,
        )?;
        let copy_of_prior = call(py, "copy", "deepcopy", (&prior,), None)?;
        let powers = call(
            py,
            "quorune.creature_power_damage",
            "with_occurrence_power_departure",
            (host, card, copy_of_prior),
            None,
        )?;
        let characteristics = call(
            py,
            "quorune.death_history_names",
            "capture_departure_rules_names",
            (host, card, powers),
            None,
        )?;
        let mut links = Vec::new();
        for id in card.getattr("attachments")?.try_iter()? {
            let id = id?;
            if cards.contains(&id)? {
                links.push(cards.get_item(id)?.getattr("ref")?);
            }
        }
        let attachment = call(
            py,
            "quorune.attachments",
            "attachment_target_ref",
            (cards, state.getattr("players")?, card),
            None,
        )?;
        let snapshot = fields!(py,
            "origin" => zone,
            "controller" => card.getattr("controller")?,
            "logical_object_id" => card.getattr("logical_object_id")?,
            "conditional_returns" => returns,
            "characteristics" => characteristics,
            "counters" => dict_copy(&card.getattr("counters")?)?,
            "attachments" => tuple(py, &links)?,
            "attached_to" => attachment,
            "trigger_sources" => sources,
            "putting_player" => player,
            "copy_snapshot" => entry_copy(host, card, &prior)?,
        );
        let departure = call(
            py,
            "quorune.zone_transition_model",
            "ZoneDepartureSnapshot",
            (),
            Some(&snapshot),
        )?;
        tuple(py, &[card.clone(), departure])
    }

    #[staticmethod]
    fn capture_batch<'py>(
        host: &Value<'py>,
        changes: &Value<'py>,
        sources: &Value<'py>,
        putting_players: &Bound<'py, PyDict>,
    ) -> PyResult<Bound<'py, PyTuple>> {
        let py = host.py();
        let cards = host.getattr("state")?.getattr("cards")?;
        let departures = changes_with_ids(changes)?
            .into_iter()
            .map(|(id, _)| {
                let player = putting_players
                    .get_item(&id)?
                    .unwrap_or_else(|| py.None().into_bound(py));
                Self::capture(host, &cards.get_item(id)?, sources, &player)
            })
            .collect::<PyResult<Vec<_>>>()?;
        PyTuple::new(py, departures)
    }

    #[staticmethod]
    fn prepare_replacement<'py>(
        host: &Value<'py>,
        card: &Value<'py>,
        destination: &Value<'py>,
        args: &Bound<'py, PyDict>,
    ) -> PyResult<Value<'py>> {
        let py = host.py();
        let field = |key: &str| -> PyResult<Value<'py>> { args.as_any().get_item(key) };
        let controller = field("controller")?;
        let characteristics = field("entry_characteristics")?;
        let mut selections =
            PyTuple::new(py, values(&field("replacement_selections")?)?)?.into_any();
        let mut prepared = field("prepared_replacement")?;
        if truth(&field("library_face_down_entry")?)? {
            let controller = if truth(&controller)? {
                controller.clone()
            } else {
                card.getattr("owner")?
            };
            let options = fields!(py, "controller" => controller,
                "characteristics" => &characteristics, "selections" => &selections, "cloaked" => field("cloaked")?);
            prepared = call(
                py,
                "quorune.manifest",
                "prepare_manifest_entry_replacement",
                (host, card),
                Some(&options),
            )?;
            selections = tuple(py, &[])?;
        }
        let options = fields!(py,
            "destination_controller" => controller,
            "entry_characteristics" => characteristics,
            "requested_tapped" => truth(&field("tapped")?)?,
            "entry_pay_life" => field("entry_pay_life")?,
            "transition_kind" => field("transition_kind")?,
            "selections" => selections,
            "prepared" => prepared,
            "error_type" => attr(py, "quorune.errors", "GameRuleError")?,
            "discard_effect_origin" => field("discard_effect_origin")?,
        );
        call(
            py,
            "quorune.semantic_runtime.zone_replacements",
            "prepare_zone_change_replacement",
            (host, card, destination),
            Some(&options),
        )
    }

    #[staticmethod]
    fn entry_characteristics<'py>(
        host: &Value<'py>,
        card: &Value<'py>,
        face: &Value<'py>,
        facedown: &Value<'py>,
        destination: &Value<'py>,
        cloaked: &Value<'py>,
        meld: &Value<'py>,
        type_setting: &Value<'py>,
    ) -> PyResult<Value<'py>> {
        let py = host.py();
        if !meld.is_none() {
            return call(
                py,
                "quorune.meld_entry",
                "meld_entry_characteristics",
                (card, meld, destination),
                None,
            );
        }
        let options = fields!(py, "cloaked" => cloaked, "type_setting" => type_setting);
        call(
            py,
            "quorune.entry_results",
            "prospective_zone_entry",
            (host, card, face, facedown, destination.eq("battlefield")?),
            Some(&options),
        )
    }

    #[staticmethod]
    fn entry_life<'py>(host: &Value<'py>, replacement: &Value<'py>) -> PyResult<Value<'py>> {
        let py = host.py();
        let amount = replacement.getattr("entry_life_payment")?;
        if !truth(&amount)? {
            return Ok(py.None().into_bound(py));
        }
        let controller = replacement.getattr("resolved_destination_controller")?;
        if !replacement.getattr("destination")?.eq("battlefield")? || controller.is_none() {
            return Err(rule_error(
                py,
                "Entry life payments require a battlefield controller",
            ));
        }
        match call(
            py,
            "quorune.life_state",
            "prepare_life_payment",
            (host, controller, amount),
            None,
        ) {
            Err(error)
                if error.matches(py, attr(py, "quorune.life_state", "LifeStateError")?)? =>
            {
                let message = error.value(py).str()?.to_string_lossy().into_owned();
                let wrapped = rule_error(py, &message);
                wrapped.set_cause(py, Some(error));
                Err(wrapped)
            }
            result => result,
        }
    }
}
