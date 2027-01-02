//! Prospective battlefield characteristics and their single committed entry journal.

use np_python_bridge::python_scalar_bridge::{
    Value, attr, call, dict_copy, fields, map, string, truth, tuple, values,
};
use pyo3::prelude::*;
use pyo3::types::{PyBool, PyDict, PyInt, PyList, PySet, PyString, PyTuple};

const OWNER: &str = "quorune.entry_results";
const CONTINUOUS: &str = "quorune.continuous_effect_state";
const EFFECT: &str = "quorune.continuous_effect_model";
const BORG: &str = "quorune.rules.borg_entry_setting";

fn err(py: Python<'_>, module: &str, name: &str, message: &str) -> PyErr {
    match call(py, module, name, (message,), None) {
        Ok(instance) => PyErr::from_value(instance),
        Err(error) => error,
    }
}

fn invalid(message: &str) -> PyErr {
    pyo3::exceptions::PyValueError::new_err(message.to_owned())
}
fn game_error(py: Python<'_>, message: &str) -> PyErr {
    err(py, "quorune.errors", "GameRuleError", message)
}
fn empty(py: Python<'_>) -> PyResult<Value<'_>> {
    tuple(py, &[])
}
fn none(py: Python<'_>) -> Value<'_> {
    py.None().into_bound(py)
}
fn integer(value: &Value<'_>) -> bool {
    value.get_type().is(&value.py().get_type::<PyInt>())
}
fn is_tuple(value: &Value<'_>) -> bool {
    value.get_type().is(&value.py().get_type::<PyTuple>())
}

fn assimilates(addition: &Value<'_>) -> PyResult<bool> {
    let py = addition.py();
    let enabled = addition.getattr("assimilate")?;
    if enabled.is(&PyBool::new(py, false)) {
        return Ok(false);
    }
    let colors = addition.getattr("colors")?;
    let subtypes = addition.getattr("creature_subtypes")?;
    if !enabled.is(&PyBool::new(py, true))
        || !addition.getattr("prospective")?.is(&PyBool::new(py, true))
        || !addition.getattr("creature_base_stats")?.is_none()
        || !is_tuple(&colors)
        || !is_tuple(&subtypes)
        || truth(&colors)?
        || truth(&subtypes)?
    {
        return Err(invalid(
            "Assimilation requires only its prospective type change",
        ));
    }
    Ok(true)
}

fn validate(addition: &Value<'_>) -> PyResult<()> {
    let py = addition.py();
    let source = addition.getattr("source")?;
    if !source.is_instance(&attr(py, CONTINUOUS, "ResolutionEffectSource")?)? {
        return Err(invalid(
            "Entry characteristics require their typed resolving source",
        ));
    }
    if assimilates(addition)? {
        return Ok(());
    }
    let colors = addition.getattr("colors")?;
    let prospective = addition.getattr("prospective")?;
    let subtypes = addition.getattr("creature_subtypes")?;
    let stats = addition.getattr("creature_base_stats")?;
    if !stats.is_none() {
        if !is_tuple(&stats)
            || stats.len()? != 2
            || !prospective.is(&PyBool::new(py, true))
            || !is_tuple(&colors)
            || !is_tuple(&subtypes)
            || truth(&colors)?
            || truth(&subtypes)?
        {
            return Err(invalid(
                "Animated entry requires its prospective creature and fixed base characteristics",
            ));
        }
        let power = stats.get_item(0)?;
        let toughness = stats.get_item(1)?;
        if !integer(&power)
            || power.lt(0)?
            || power.gt(9)?
            || !integer(&toughness)
            || toughness.lt(1)?
            || toughness.gt(9)?
        {
            return Err(invalid(
                "Animated entry requires its prospective creature and fixed base characteristics",
            ));
        }
        return Ok(());
    }
    let failure = || invalid("Entry characteristics require distinct canonical colors");
    if !is_tuple(&colors)
        || (!truth(&colors)? && !prospective.is(&PyBool::new(py, true)))
        || PySet::new(py, values(&colors)?)?.len() != colors.len()?
    {
        return Err(failure());
    }
    for color in colors.try_iter()? {
        let color = color?;
        if !color.get_type().is(&py.get_type::<PyString>())
            || !matches!(
                color.extract::<String>()?.as_str(),
                "W" | "U" | "B" | "R" | "G"
            )
        {
            return Err(failure());
        }
    }
    if !prospective.get_type().is(&py.get_type::<PyBool>())
        || (truth(&prospective)? && truth(&colors)?)
    {
        return Err(invalid(
            "Prospective entry additions require an exact subtype-only result",
        ));
    }
    let failure = || invalid("Entry characteristics require distinct canonical creature subtypes");
    if !is_tuple(&subtypes)
        || !truth(&subtypes)?
        || PySet::new(py, values(&subtypes)?)?.len() != subtypes.len()?
    {
        return Err(failure());
    }
    for subtype in subtypes.try_iter()? {
        let subtype = subtype?;
        if !subtype.get_type().is(&py.get_type::<PyString>())
            || !truth(&subtype)?
            || !call(
                py,
                "quorune.creature_subtypes",
                "canonical_creature_subtype",
                (&subtype,),
                None,
            )?
            .eq(&subtype)?
        {
            return Err(failure());
        }
    }
    Ok(())
}

fn capture<'py>(
    host: &Value<'py>,
    card: &Value<'py>,
    face: &Value<'py>,
    battlefield: Option<&Value<'py>>,
) -> PyResult<Value<'py>> {
    let py = host.py();
    let args = fields!(py,"card"=>card,"enter_face"=>face);
    if let Some(battlefield) = battlefield {
        args.set_item("battlefield_entry", battlefield)?;
    }
    call(
        py,
        "quorune.entry_counters",
        "capture_prospective_entry_characteristics",
        (host,),
        Some(&args),
    )
}

fn prospective<'py>(
    host: &Value<'py>,
    card: &Value<'py>,
    face: &Value<'py>,
    addition: &Value<'py>,
) -> PyResult<Value<'py>> {
    let py = host.py();
    let facts = capture(host, card, face, None)?;
    let values = facts.get_item(0)?;
    if !addition.is_none() && assimilates(addition)? {
        return call(py, BORG, "characteristics", (values,), None);
    }
    if addition.is_none() || !truth(&addition.getattr("prospective")?)? {
        return Ok(values);
    }
    let line = facts.get_item(1)?;
    let types = call(
        py,
        "quorune.characteristic_evaluation",
        "type_parts",
        (&line,),
        None,
    )?;
    let card_types = types.get_item(0)?;
    let subtypes = types.get_item(1)?;
    let stats = addition.getattr("creature_base_stats")?;
    let row = dict_copy(&values)?;
    if !stats.is_none() {
        let line = line.extract::<String>()?;
        let mut sides = line.splitn(2, " — ");
        let primary = sides.next().unwrap_or_default();
        let subtype = sides.next();
        let renamed = if card_types.contains("creature")? {
            line.clone()
        } else if let Some(subtype) = subtype {
            format!("{primary} Creature — {subtype}")
        } else {
            format!("{primary} Creature")
        };
        row.set_item("type_line", renamed)?;
        row.set_item("power", stats.get_item(0)?.str()?)?;
        row.set_item("toughness", stats.get_item(1)?.str()?)?;
        return Ok(row.into_any());
    }
    if !card_types.contains("creature")? && !card_types.contains("kindred")? {
        return Ok(values);
    }
    let mut added = Vec::new();
    for kind in addition.getattr("creature_subtypes")?.try_iter()? {
        let kind = kind?;
        if !subtypes.contains(&kind)? {
            added.push(kind.call_method0("title")?.extract::<String>()?);
        }
    }
    if added.is_empty() {
        return Ok(values);
    }
    row.set_item(
        "type_line",
        format!(
            "{}{}{}",
            line.str()?,
            if truth(&subtypes)? { " " } else { " — " },
            added.join(" ")
        ),
    )?;
    Ok(row.into_any())
}

fn prepare<'py>(
    state: &Value<'py>,
    changes: &Value<'py>,
    additions: &Value<'py>,
) -> PyResult<Value<'py>> {
    let py = state.py();
    if !additions.is_none() && !map(additions)? {
        return Err(game_error(
            py,
            "Entry characteristics require a map keyed by the entering cards",
        ));
    }
    if !truth(additions)? {
        return empty(py);
    }
    let cards = state.getattr("cards")?;
    let entrants = PyDict::new(py);
    for change in changes.try_iter()? {
        let change = change?;
        let id = change.get_item(0)?;
        let destination = change.get_item(1)?;
        let card = cards.call_method1("get", (&id,))?;
        if card.is_none()
            || !card.getattr("zone")?.eq("graveyard")?
            || !truth(&card.getattr("is_card_object")?)?
            || !destination.eq("battlefield")?
            || entrants.contains(&id)?
        {
            return Err(game_error(
                py,
                "Entry characteristics require distinct graveyard cards entering the battlefield",
            ));
        }
        entrants.set_item(
            id,
            call(
                py,
                "operator",
                "add",
                (card.getattr("zone_change_counter")?, 1),
                None,
            )?,
        )?;
    }
    let failure = || {
        game_error(
            py,
            "Entry characteristics require typed results and a continuous-effect journal",
        )
    };
    if state.getattr("continuous_effects")?.is_none() {
        return Err(failure());
    }
    let kind = attr(py, OWNER, "EntryCharacteristicAddition")?;
    let mut next = Vec::new();
    for (key, addition) in dict_copy(additions)?.iter() {
        let Some(counter) = entrants.get_item(&key)? else {
            return Err(failure());
        };
        if !addition.is_instance(&kind)? {
            return Err(failure());
        }
        next.push(tuple(py, &[key, counter, addition])?);
    }
    tuple(py, &next)
}

fn prospective_batch<'py>(
    state: &Value<'py>,
    changes: &Value<'py>,
    additions: &Value<'py>,
    tapped: &Value<'py>,
) -> PyResult<Value<'py>> {
    let py = state.py();
    let result = prepare(state, changes, additions)?;
    let live = PySet::empty(py)?;
    for change in changes.try_iter()? {
        let change = change?;
        if change.get_item(1)?.eq("battlefield")? {
            live.add(change.get_item(0)?)?;
        }
    }
    let tapped = if truth(tapped)? {
        dict_copy(tapped)?
    } else {
        PyDict::new(py)
    };
    for (key, value) in tapped.iter() {
        if !live.contains(key)? || !value.get_type().is(&py.get_type::<PyBool>()) {
            return Err(game_error(
                py,
                "Per-object tappedness must describe entering battlefield objects",
            ));
        }
    }
    tuple(py, &[result, tapped.into_any()])
}

fn component<'py>(
    py: Python<'py>,
    layer: &str,
    sub: &str,
    operations: &[Value<'py>],
    opts: Option<&Bound<'py, PyDict>>,
) -> PyResult<Value<'py>> {
    let layer = attr(py, EFFECT, "Layer")?.getattr(layer)?;
    call(
        py,
        CONTINUOUS,
        "ResolutionContinuousComponent",
        (layer, sub, tuple(py, operations)?),
        opts,
    )
}

fn committed_components<'py>(addition: &Value<'py>) -> PyResult<Value<'py>> {
    let py = addition.py();
    let stats = addition.getattr("creature_base_stats")?;
    let operation = attr(py, EFFECT, "ContinuousOperation")?;
    if !stats.is_none() {
        let ty = operation.call(
            ("add_types", ("Creature",)),
            Some(&fields!(py,"field"=>"card_types")),
        )?;
        let fixed = operation.call1((
            "set_power_toughness",
            (stats.get_item(0)?, stats.get_item(1)?),
        ))?;
        return tuple(
            py,
            &[
                component(py, "TYPE", "4", &[ty], None)?,
                component(py, "POWER_TOUGHNESS", "7b", &[fixed], None)?,
            ],
        );
    }
    let mut subtypes = Vec::new();
    for word in addition.getattr("creature_subtypes")?.try_iter()? {
        subtypes.push(word?.call_method0("title")?);
    }
    let add_subtypes = operation.call(
        ("add_types", tuple(py, &subtypes)?),
        Some(&fields!(py,"field"=>"subtypes")),
    )?;
    let filter = fields!(py,"applies"=>attr(py,"quorune.continuous_type_dependencies","CREATURE_SUBTYPE_BATTLEFIELD_QUERY")?);
    let mut parts = vec![component(py, "TYPE", "4", &[add_subtypes], Some(&filter))?];
    let colors = addition.getattr("colors")?;
    if truth(&colors)? {
        parts.push(component(
            py,
            "COLOR",
            "5",
            &[operation.call1(("add_colors", colors))?],
            None,
        )?);
    }
    tuple(py, &parts)
}

fn commit<'py>(host: &Value<'py>, prepared: &Value<'py>) -> PyResult<()> {
    if !truth(prepared)? {
        return Ok(());
    }
    let py = host.py();
    let all = host.getattr("state")?.getattr("cards")?;
    let groups = PyDict::new(py);
    for entry in prepared.try_iter()? {
        let entry = entry?;
        let card = all.call_method1("get", (entry.get_item(0)?,))?;
        if !card.is_none()
            && card.getattr("zone")?.eq("battlefield")?
            && card
                .getattr("zone_change_counter")?
                .eq(entry.get_item(1)?)?
        {
            let group =
                groups.call_method1("setdefault", (entry.get_item(2)?, PyList::empty(py)))?;
            group.call_method1("append", (card,))?;
        }
    }
    let duration = attr(py, EFFECT, "ContinuousEffectDuration")?.getattr("ZONE_OBJECT")?;
    for (addition, cards) in groups.iter() {
        if assimilates(&addition)? {
            call(
                py,
                BORG,
                "commit_graveyard_entries",
                (host, addition.getattr("source")?, cards),
                None,
            )?;
            continue;
        }
        let args = fields!(py,"source"=>addition.getattr("source")?,"targets"=>cards,
            "components"=>committed_components(&addition)?,"duration"=>&duration);
        call(
            py,
            CONTINUOUS,
            "create_resolution_continuous_effect_components",
            (host,),
            Some(&args),
        )?;
    }
    Ok(())
}

#[pyclass(module = "_np_rules_native")]
pub struct EntryCharacteristicPlans;

#[test]
fn shuffled_manifest_is_a_complete_instruction_without_general_exile_permission() {
    let body = "Exile it and the top card of your library in a face-down pile, shuffle that pile, then manifest those cards.";
    assert!(EntryCharacteristicPlans::manifest_shuffled_pile_clause(
        body
    ));
    for changed in [
        body.replace("your library", "their library"),
        body.replace("face-down", "face-up"),
        body.replace("shuffle that pile, ", ""),
        body.replace("those cards", "one card"),
    ] {
        assert!(!EntryCharacteristicPlans::manifest_shuffled_pile_clause(
            &changed
        ));
    }
    for cloak in [false, true] {
        assert!(!EntryCharacteristicPlans::face_down_entry_source_zone(
            "exile", cloak
        ));
    }
}

#[test]
fn cloud_kernel() {
    let body = "it becomes an Aura with enchant creature. Manifest the top card of your library and attach this enchantment to it.";
    assert!(EntryCharacteristicPlans::manifest_aura_clause(body));
    assert!(!EntryCharacteristicPlans::manifest_aura_clause(
        &body.replace("creature", "permanent")
    ));
    assert!(!EntryCharacteristicPlans::manifest_aura_clause(
        &body.replace("your", "their")
    ));
}

#[pymethods]
impl EntryCharacteristicPlans {
    #[staticmethod]
    fn manifest_aura_clause(text: &str) -> bool {
        text.eq_ignore_ascii_case(
            "it becomes an Aura with enchant creature. Manifest the top card of your library and attach this enchantment to it.",
        )
    }

    #[staticmethod]
    fn manifest_shuffled_pile_clause(text: &str) -> bool {
        text.eq_ignore_ascii_case(concat!(
            "exile it and the top card of your library in a face-down pile, ",
            "shuffle that pile, then manifest those cards."
        ))
    }

    #[staticmethod]
    fn manifest_hand_clause(text: &str) -> bool {
        text.eq_ignore_ascii_case("manifest a card from your hand.")
    }

    #[staticmethod]
    fn face_down_entry_source_zone(zone: &str, cloaked: bool) -> bool {
        zone == "library" || (zone == "hand" && !cloaked)
    }

    #[staticmethod]
    fn tapped_and_untap_step_source(text: &str) -> Option<String> {
        text.trim()
            .replace('’', "'")
            .to_ascii_lowercase()
            .strip_suffix(" enters tapped and doesn't untap during your untap step.")
            .filter(|name| !name.is_empty() && name.trim() == *name)
            .map(str::to_owned)
    }

    #[staticmethod]
    fn historic_source_untap_subject(text: &str) -> Option<String> {
        let normalized = text
            .split_whitespace()
            .collect::<Vec<_>>()
            .join(" ")
            .to_ascii_lowercase();
        normalized
            .strip_prefix("whenever you cast a historic spell, untap ")?
            .strip_suffix('.')
            .filter(|name| !name.is_empty() && name.trim() == *name)
            .map(str::to_owned)
    }

    #[staticmethod]
    fn validate(addition: &Value<'_>) -> PyResult<()> {
        validate(addition)
    }
    #[staticmethod]
    fn attack_suppression_text(text: &str) -> bool {
        text.split_whitespace()
            .collect::<Vec<_>>()
            .join(" ")
            .replace('’', "'")
            .eq_ignore_ascii_case(concat!(
                "up to one target artifact, creature, or planeswalker an opponent controls loses all ",
                "abilities until your next turn. if it's a creature, it also has base power and ",
                "toughness 2/2 until your next turn."
            ))
    }

    #[staticmethod]
    fn attack_suppression_recipient(
        types: Vec<String>,
        controller: &str,
        actor: &str,
        phased_out: bool,
    ) -> Option<bool> {
        if controller == actor || phased_out {
            return None;
        }
        let creature = types.iter().any(|kind| kind == "creature");
        (creature
            || types
                .iter()
                .any(|kind| matches!(kind.as_str(), "artifact" | "planeswalker")))
        .then_some(creature)
    }

    #[staticmethod]
    fn prospective<'py>(
        host: &Value<'py>,
        card: &Value<'py>,
        face: &Value<'py>,
        addition: &Value<'py>,
    ) -> PyResult<Value<'py>> {
        prospective(host, card, face, addition)
    }
    #[staticmethod]
    fn prepare<'py>(
        state: &Value<'py>,
        changes: &Value<'py>,
        additions: &Value<'py>,
    ) -> PyResult<Value<'py>> {
        prepare(state, changes, additions)
    }
    #[staticmethod]
    fn batch<'py>(
        state: &Value<'py>,
        changes: &Value<'py>,
        additions: &Value<'py>,
        tapped: &Value<'py>,
    ) -> PyResult<Value<'py>> {
        prospective_batch(state, changes, additions, tapped)
    }
    #[staticmethod]
    fn commit<'py>(host: &Value<'py>, prepared: &Value<'py>) -> PyResult<()> {
        commit(host, prepared)
    }
    #[staticmethod]
    fn prospective_zone<'py>(
        host: &Value<'py>,
        card: &Value<'py>,
        face: &Value<'py>,
        down: bool,
        battle: &Value<'py>,
        cloaked: bool,
        setting: &Value<'py>,
    ) -> PyResult<Value<'py>> {
        let py = host.py();
        let enchant = "quorune.rules.entry_enchantment_setting";
        if down {
            let mask = if cloaked {
                call(py, "quorune.manifest", "cloak_characteristics", (), None)?
            } else {
                PyDict::new(py).into_any()
            };
            let no = PyList::empty(py);
            let data = fields!(py,"name"=>"","type_line"=>"Creature","mana_cost"=>"","mana_value"=>0,"text"=>"","colors"=>&no,
                "keywords"=>mask.call_method1("get",("abilities",&no))?,"ability_fragments"=>mask.call_method1("get",("ability_fragments",&no))?,
                "power"=>"2","toughness"=>"2");
            return tuple(py, &[data.into_any(), string(py, "Creature")]);
        }
        let output = capture(host, card, face, Some(battle))?;
        if setting.is_none() {
            return Ok(output);
        }
        let projected = call(
            py,
            enchant,
            "resolution_entry_type_characteristics",
            (output.get_item(0)?, setting),
            None,
        )?;
        tuple(py, &[projected.clone(), projected.get_item("type_line")?])
    }
    #[staticmethod]
    fn copy_preview<'py>(
        host: &Value<'py>,
        card: &Value<'py>,
        replacement: &Value<'py>,
        characteristics: &Value<'py>,
        line: &Value<'py>,
        enchants: &Value<'py>,
        type_setting: &Value<'py>,
    ) -> PyResult<Value<'py>> {
        let py = host.py();
        let copied = call(
            py,
            "quorune.entry_copy",
            "copied_entry_preview",
            (card, replacement),
            None,
        )?;
        if copied.is_none() {
            return tuple(
                py,
                &[
                    copied,
                    characteristics.clone(),
                    line.clone(),
                    enchants.clone(),
                ],
            );
        }
        let raw = replacement
            .getattr("event")?
            .getattr("payload")?
            .get_item("entry_copy")?;
        let mut data = call(
            py,
            "quorune.rules.room_copy_values",
            "room_copy_characteristics",
            (&copied, raw),
            None,
        )?;
        if !type_setting.is_none() {
            data = call(
                py,
                "quorune.rules.entry_enchantment_setting",
                "resolution_entry_type_characteristics",
                (data, type_setting),
                None,
            )?;
        }
        let line = data.get_item("type_line")?.str()?.into_any();
        let enchant = host.call_method1("_compiled_enchant_spec", (&copied,))?;
        tuple(py, &[copied, data, line, enchant])
    }
}
