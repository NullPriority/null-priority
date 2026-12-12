use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use pyo3::types::{PyBool, PyDict, PyList, PyString};

use crate::python_scalar_bridge::{
    Value, attr, call, dict_copy, exact_fields, exact_int, fields, get, map, string, truth, tuple,
};

const OWNER: &str = "quorune.token_copy_references";
const RECIPE: &str = "quorune.token_copy_recipes";
const ATTACH: &str = "quorune.attachment_references";
const PAYMENT: &str = "quorune.rules.attached_copy_payment";
const PAID: &str = "quorune.rules.paid_entrant_artifact_copy";
const TEMPORARY: &str = "quorune.rules.temporary_occurrence_copy";
const RECIPIENTS: &str = "quorune.rules.token_copy_recipients";
const CAST_TARGET: &str = "quorune.rules.cast_target_copy";
const DEATH_COPY: &str = "quorune.rules.linked_death_token_copy";
const SPELL_COPY: &str = "quorune.rules.event_spell_copy";
const SPELL_MODEL: &str = "quorune.event_spell_copy_model";
const GRAVEYARD_ENTRY: &str = "quorune.rules.unpaid_creature_entry";
const TRIGGERS: &str = "quorune.trigger_processing";
const IMMUTABLE: &str = "quorune.replacement.immutable";
const COPY_REF: &str = "token_copy_references_v1";
const COPY_PAY: &str = "attached_copy_payment_v1";
const ATTACH_SNAPSHOT: &str = "source_attachment_snapshot";
const SOURCE_ID: &str = "source_logical_object_id";
const EVENT_OBJECT: &str = "event_object";

fn none(py: Python<'_>) -> Value<'_> {
    py.None().into_bound(py)
}

fn error_of(kind: PyResult<Value<'_>>, msg: &str) -> PyErr {
    match kind.and_then(|class| class.call1((msg,))) {
        Ok(instance) => PyErr::from_value(instance),
        Err(error) => error,
    }
}

fn invalid(py: Python<'_>, msg: &str) -> PyErr {
    error_of(attr(py, RECIPE, "TokenCopyRecipeError"), msg)
}

fn validation(msg: &str) -> PyErr {
    PyValueError::new_err(msg.to_owned())
}

fn capture_snapshot<'py>(host: &Value<'py>, card: &Value<'py>) -> PyResult<Value<'py>> {
    let py = host.py();
    if truth(&card.getattr("phased_out")?)? {
        return Err(invalid(py, "Copy reference is phased out"));
    }
    if truth(&card.getattr("face_down")?)?
        && !call(
            py,
            "quorune.face_down_characteristics_model",
            "face_down_characteristics_mode",
            (host,),
            None,
        )?
        .eq(1)?
    {
        return Err(invalid(
            py,
            "Face-down copiable characteristics are not represented by this recipe",
        ));
    }
    let value = call(
        py,
        "quorune.token_creation",
        "token_copy_snapshot",
        (host, card),
        None,
    )?;
    Ok(fields!(py, "object_id" => card.getattr("object_id")?, "logical_object_id" => card.getattr("logical_object_id")?,
        "ref" => card.getattr("ref")?, "zone" => card.getattr("zone")?, "snapshot" => value).into_any())
}

fn snapshot<'py>(host: &Value<'py>, card: &Value<'py>) -> PyResult<Value<'py>> {
    // The observer is a Python host callback used by neighboring transaction witnesses.
    call(host.py(), OWNER, "_snapshot", (host, card), None)
}

fn cards<'py>(host: &Value<'py>) -> PyResult<Value<'py>> {
    host.getattr("state")?.getattr("cards")
}

fn lookup<'py>(values: &Value<'py>, key: &Value<'py>) -> PyResult<Value<'py>> {
    values.call_method1("get", (key,))
}

fn get_or<'py>(mapping: &Value<'py>, key: &str, default: &Value<'py>) -> PyResult<Value<'py>> {
    mapping.call_method1("get", (key, default))
}

fn occurrence<'py>(item: &Value<'py>) -> PyResult<Value<'py>> {
    let context = item.getattr("context")?;
    get_or(&context, "event_context", &context)
}

fn frozen<'py>(value: &Value<'py>) -> PyResult<Value<'py>> {
    call(value.py(), IMMUTABLE, "FrozenMap", (value,), None)
}

fn thaw<'py>(value: &Value<'py>) -> PyResult<Value<'py>> {
    call(value.py(), IMMUTABLE, "thaw_value", (frozen(value)?,), None)
}

fn clone_value<'py>(value: &Value<'py>) -> PyResult<Value<'py>> {
    call(value.py(), "copy", "deepcopy", (value,), None)
}

fn replace<'py>(model: &Value<'py>, updates: &Bound<'py, PyDict>) -> PyResult<Value<'py>> {
    call(
        model.py(),
        "dataclasses",
        "replace",
        (model,),
        Some(updates),
    )
}

fn cast_target(effect: &Value<'_>) -> PyResult<bool> {
    truth(&call(
        effect.py(),
        CAST_TARGET,
        "represents_cast_target_copy",
        (effect,),
        None,
    )?)
}

fn any_cast_target(effects: &Value<'_>) -> PyResult<bool> {
    for effect in effects.try_iter()? {
        if cast_target(&effect?)? {
            return Ok(true);
        }
    }
    Ok(false)
}

fn is_entry_copy(program: &Value<'_>) -> PyResult<bool> {
    truth(&call(
        program.py(),
        "quorune.rules.trigger_limits",
        "uses_enchantment_entry_copy_limit",
        (program,),
        None,
    )?)
}

fn source_id<'py>(item: &Value<'py>) -> PyResult<Value<'py>> {
    let source = item.getattr("source_object_id")?;
    if truth(&source)? {
        Ok(source)
    } else {
        item.getattr("card_object_id")
    }
}

fn identity_tuple<'py>(card: &Value<'py>, zone: &str) -> PyResult<Value<'py>> {
    tuple(
        card.py(),
        &[
            card.getattr("object_id")?,
            card.getattr("logical_object_id")?,
            string(card.py(), zone),
        ],
    )
}

fn attachment_identity<'py>(
    host: &Value<'py>,
    item: &Value<'py>,
    kind: &str,
    type_filter: &Value<'py>,
) -> PyResult<Value<'py>> {
    let py = host.py();
    let ctx = item.getattr("context")?;
    let version = lookup(&ctx, &attr(py, ATTACH, "ATTACHMENT_INFORMATION_VERSION")?)?;
    if !exact_int(&version, 1)? {
        return Err(invalid(
            py,
            "Attached copy requires versioned attachment information",
        ));
    }
    let snapshot = attr(py, ATTACH, "SourceAttachmentSnapshot")?
        .call_method1("from_dict", (get(&ctx, ATTACH_SNAPSHOT)?,))?;
    let source_id = source_id(item)?;
    let logical = get(&ctx, SOURCE_ID)?;
    let relation = attr(py, ATTACH, "AttachmentReferenceKind")?.getattr(if kind == "equipped" {
        "EQUIPPED"
    } else {
        "ENCHANTED"
    })?;
    let spec_kwargs = fields!(py, "schema_version" => 2);
    let spec = attr(py, ATTACH, "AttachmentReferenceSpec")?
        .call((relation, type_filter), Some(&spec_kwargs))?;
    let kwargs =
        fields!(py, "source_object_id" => &source_id, "source_logical_object_id" => &logical);
    let cards = cards(host)?;
    let current = call(
        py,
        ATTACH,
        "resolve_source_attachment",
        (&cards, snapshot.call_method0("to_dict")?, spec),
        Some(&kwargs),
    )?;
    if !current.is_none() {
        return identity_tuple(&current, "battlefield");
    }
    let source = lookup(&cards, &source_id)?;
    if !source.is_none() && source.getattr("logical_object_id")?.eq(&logical)? {
        return Ok(none(py));
    }
    let previous = snapshot.getattr("attached_object")?;
    if previous.is_none() {
        Ok(none(py))
    } else {
        identity_tuple(&previous, "battlefield")
    }
}

fn seal<'py>(item: &Value<'py>) -> PyResult<Value<'py>> {
    attr(item.py(), OWNER, "_AttachedCopySeal")?.call_method1("from_item", (item,))
}

fn paid_identity<'py>(item: &Value<'py>, required: bool) -> PyResult<Value<'py>> {
    let identity = seal(item)?.getattr("qualified")?;
    if identity.is_none() {
        if required {
            return Err(validation(
                "Paid attachment copy requires a sealed recipient",
            ));
        }
        return Ok(identity);
    }
    identity_tuple(&identity, "battlefield")
}

fn current_attachment<'py>(host: &Value<'py>, card: &Value<'py>) -> PyResult<Value<'py>> {
    let py = host.py();
    let identity = call(
        py,
        ATTACH,
        "AttachmentObjectIdentity",
        (
            card.getattr("object_id")?,
            card.getattr("logical_object_id")?,
            card.getattr("ref")?,
        ),
        None,
    )?;
    let data = host.call_method1("_effective_card_data", (card,))?;
    let types = effective_types(host, &data)?;
    call(
        py,
        OWNER,
        "_DepartedAttachmentModel",
        (
            identity,
            get_or(&data, "controller", &card.getattr("controller")?)?,
            types.contains("creature")?,
        ),
        None,
    )
}

fn type_line<'py>(data: &Value<'py>) -> PyResult<Value<'py>> {
    let line = get(data, "type_line")?;
    if truth(&line)? {
        call(data.py(), "builtins", "str", (line,), None)
    } else {
        Ok(string(data.py(), ""))
    }
}

fn effective_types<'py>(host: &Value<'py>, data: &Value<'py>) -> PyResult<Value<'py>> {
    host.call_method1("_type_parts", (type_line(data)?,))?
        .get_item(0)
}

fn observe_departure<'py>(
    host: &Value<'py>,
    item: &Value<'py>,
    card: &Value<'py>,
) -> PyResult<Value<'py>> {
    let py = host.py();
    let seal = seal(item)?;
    let qualified = seal.getattr("qualified")?;
    if !qualified.is_none()
        && !card
            .getattr("logical_object_id")?
            .eq(qualified.getattr("logical_object_id")?)?
    {
        return Err(validation(
            "Attached copy managed departure changed the qualified incarnation",
        ));
    }
    replace(
        &seal,
        &fields!(py, "departure" => current_attachment(host, card)?),
    )?
    .call_method0("to_dict")
}

fn bind_payment<'py>(
    host: &Value<'py>,
    item: &Value<'py>,
    raw: &Value<'py>,
) -> PyResult<Value<'py>> {
    let py = host.py();
    let parts = call(py, PAYMENT, "attached_copy_payment_parts", (raw,), None)?;
    let program = lookup(&host.getattr("semantics")?, &item.getattr("semantic_key")?)?;
    if program.is_none()
        || program.getattr("effects")?.len()? != 1
        || !frozen(&program.getattr("effects")?.get_item(0)?)?.eq(frozen(raw)?)?
        || !truth(&host.call_method1("semantic_program_is_current_trusted", (&program,))?)?
    {
        return Err(validation(
            "Attached copy payment requires its trusted resolving ability",
        ));
    }
    let actor = item.getattr("controller")?;
    let fallback = dict_copy(&parts.get_item(2)?)?;
    fallback.set_item("controller", &actor)?;
    let identity = attachment_identity(host, item, "enchanted", &string(py, "creature"))?;
    if identity.is_none() {
        return Ok(fallback.into_any());
    }
    let object = identity.get_item(0)?;
    let logical = identity.get_item(1)?;
    let seal = seal(item)?;
    if !seal.getattr("qualified")?.is_none() {
        return Err(validation(
            "Attached copy payment cannot qualify its recipient twice",
        ));
    }
    let card = lookup(&cards(host)?, &object)?;
    let model = if !card.is_none()
        && card.getattr("zone")?.eq("battlefield")?
        && card.getattr("logical_object_id")?.eq(&logical)?
    {
        if truth(&card.getattr("phased_out")?)? {
            return Ok(fallback.into_any());
        }
        current_attachment(host, &card)?
    } else {
        seal.getattr("departure")?
    };
    let id = if model.is_none() {
        none(py)
    } else {
        model.getattr("identity")?
    };
    if id.is_none()
        || !id.getattr("object_id")?.eq(&object)?
        || !id.getattr("logical_object_id")?.eq(&logical)?
    {
        return Err(validation(
            "Attached copy payment lacks the original recipient's public departure facts",
        ));
    }
    if !truth(&model.getattr("creature")?)? || !model.getattr("controller")?.eq(&actor)? {
        return Ok(fallback.into_any());
    }
    let qualified = replace(&seal, &fields!(py, "qualified" => &id))?.call_method0("to_dict")?;
    item.getattr("context")?.set_item(COPY_PAY, qualified)?;
    let copy = thaw(&parts.get_item(1)?)?;
    copy.set_item("controller", &actor)?;
    copy.set_item(attr(py, PAYMENT, "FALLBACK_FIELD")?, &fallback)?;
    let result = thaw(raw)?;
    result.set_item("player", actor)?;
    result.set_item("source", id.getattr("reference")?)?;
    result.set_item("effects", PyList::new(py, [copy])?)?;
    result.set_item("declined_effects", PyList::new(py, [fallback])?)?;
    Ok(result)
}

fn reference_key<'py>(origin: &Value<'py>, index: &Value<'py>) -> PyResult<Value<'py>> {
    let py = origin.py();
    if origin.eq(attr(py, CAST_TARGET, "CAST_TARGET_COPY_ORIGIN")?)? {
        return Ok(string(py, EVENT_OBJECT));
    }
    if index.is_none() {
        return Ok(origin.clone());
    }
    Ok(string(
        py,
        &format!("target:{}", index.str()?.to_string_lossy()),
    ))
}

fn target_index(index: &Value<'_>, targets: &Value<'_>) -> PyResult<usize> {
    if index
        .get_type()
        .is(&index.py().get_type::<pyo3::types::PyInt>())
    {
        if let Ok(value) = index.extract::<usize>() {
            if value < targets.len()? {
                return Ok(value);
            }
        }
    }
    Err(invalid(index.py(), "Copy target index is invalid"))
}

fn target_fact<'py>(context: &Value<'py>, reference: &Value<'py>) -> PyResult<Value<'py>> {
    lookup(
        &get_or(
            context,
            "target_snapshots",
            PyDict::new(context.py()).as_any(),
        )?,
        reference,
    )
}

fn card_by_ref<'py>(cards: &Value<'py>, reference: &Value<'py>) -> PyResult<Value<'py>> {
    for card in cards.call_method0("values")?.try_iter()? {
        let card = card?;
        if card.getattr("ref")?.eq(reference)? {
            return Ok(card);
        }
    }
    Ok(none(cards.py()))
}

fn graveyard_target<'py>(
    host: &Value<'py>,
    item: &Value<'py>,
    index: &Value<'py>,
) -> PyResult<Value<'py>> {
    let py = host.py();
    let targets = item.getattr("targets")?;
    if !index.is_none() || targets.len()? != 1 {
        return Err(invalid(
            py,
            "A graveyard copy requires its one original target slot",
        ));
    }
    let reference = targets.get_item(0)?;
    let selected = target_fact(&item.getattr("context")?, &reference)?;
    if !map(&selected)? || !get(&selected, "zone")?.eq("graveyard")? {
        return Ok(none(py));
    }
    let card = lookup(&cards(host)?, &get(&selected, "object_id")?)?;
    if card.is_none()
        || !card.getattr("ref")?.eq(&reference)?
        || !card.getattr("zone")?.eq("graveyard")?
        || !card.getattr("owner")?.eq(item.getattr("controller")?)?
        || !card
            .getattr("zone_change_counter")?
            .eq(get(&selected, "zone_change_counter")?)?
        || !truth(&card.getattr("is_card_object")?)?
        || !effective_types(host, &host.call_method1("_effective_card_data", (&card,))?)?
            .contains("creature")?
    {
        return Ok(none(py));
    }
    identity_tuple(&card, "graveyard")
}

fn reference_identity<'py>(
    host: &Value<'py>,
    item: &Value<'py>,
    origin: &Value<'py>,
    index: &Value<'py>,
    kind: &Value<'py>,
    type_filter: &Value<'py>,
) -> PyResult<Value<'py>> {
    let py = host.py();
    if origin.eq(attr(py, RECIPE, "GRAVEYARD_TARGET_TOKEN_COPY_ORIGIN")?)? {
        return graveyard_target(host, item, index);
    }
    let uses_target = origin.eq("target")?;
    let targets = if uses_target {
        item.getattr("targets")?
    } else {
        none(py)
    };
    let selected = if index.is_none() {
        None
    } else {
        if !uses_target {
            return Err(invalid(py, "Copy target index is invalid"));
        }
        Some(target_index(index, &targets)?)
    };
    if origin.eq("source_attachment")? {
        let kind = if truth(kind)? {
            kind.extract::<String>()?
        } else {
            "enchanted".into()
        };
        return attachment_identity(host, item, &kind, type_filter);
    }
    let context = item.getattr("context")?;
    let keys = get(&context, COPY_REF)?;
    let key = reference_key(origin, index)?;
    let mut cached = if map(&keys)? {
        lookup(&keys, &key)?
    } else {
        none(py)
    };
    if origin.eq(attr(py, CAST_TARGET, "CAST_TARGET_COPY_ORIGIN")?)? {
        call(
            py,
            CAST_TARGET,
            "validate_cast_target_copy_reference",
            (item, &cached),
            None,
        )?;
    }
    if let Some(index) = selected {
        if map(&cached)? {
            let reference = targets.get_item(index)?;
            let target = target_fact(&context, &reference)?;
            if !map(&target)? {
                cached = none(py);
            } else {
                let id = get(&target, "object_id")?;
                let counter = get(&target, "zone_change_counter")?;
                let logical = format!(
                    "{}@{}",
                    id.str()?.to_string_lossy(),
                    counter.str()?.to_string_lossy()
                );
                if !get(&cached, "ref")?.eq(&reference)?
                    || !get(&cached, "object_id")?.eq(&id)?
                    || !get(&cached, "logical_object_id")?.eq(logical)?
                {
                    cached = none(py);
                }
            }
        }
    }
    if map(&cached)? {
        return tuple(
            py,
            &[
                get(&cached, "object_id")?,
                get(&cached, "logical_object_id")?,
                get(&cached, "zone")?,
            ],
        );
    }
    let cards = cards(host)?;
    if origin.eq("source")? {
        let id = source_id(item)?;
        let key = if truth(&id)? { id } else { string(py, "") };
        let card = lookup(&cards, &key)?;
        if !card.is_none()
            && card
                .getattr("logical_object_id")?
                .eq(get(&context, SOURCE_ID)?)?
        {
            return identity_tuple(&card, "battlefield");
        }
    }
    if uses_target && (targets.len()? == 1 || selected.is_some()) {
        let reference = targets.get_item(selected.unwrap_or(0))?;
        let target = target_fact(&context, &reference)?;
        let card = card_by_ref(&cards, &reference)?;
        if map(&target)?
            && !card.is_none()
            && card
                .getattr("zone_change_counter")?
                .eq(get(&target, "zone_change_counter")?)?
        {
            return identity_tuple(&card, "battlefield");
        }
    }
    if origin.eq(EVENT_OBJECT)? {
        let occurrence = occurrence(item)?;
        let card = card_by_ref(&cards, &get(&occurrence, "card")?)?;
        let logical = get(&occurrence, "card_object_identity")?;
        if !card.is_none() && truth(&logical)? {
            return tuple(
                py,
                &[
                    card.getattr("object_id")?,
                    logical,
                    string(py, "battlefield"),
                ],
            );
        }
    }
    Ok(none(py))
}

fn cast_spell_reference<'py>(host: &Value<'py>, trigger: &Value<'py>) -> PyResult<Value<'py>> {
    let py = host.py();
    let context = trigger.getattr("context")?;
    let occurrence = occurrence(trigger)?;
    let raw = lookup(
        &context,
        &attr(py, SPELL_MODEL, "EVENT_SPELL_COPY_CONTEXT")?,
    )?;
    let original = call(
        py,
        SPELL_COPY,
        "decode_event_spell_copy_source",
        (&raw,),
        None,
    )?;
    let spell = original.call_method0("item")?;
    if !spell.getattr("kind")?.eq("spell")?
        || !map(&occurrence)?
        || !get(&occurrence, "stack")?.eq(spell.getattr("ref")?)?
        || !get(&occurrence, "logical_object_id")?.eq(original.getattr("logical_object_id")?)?
        || !trigger
            .getattr("source_object_id")?
            .eq(spell.getattr("card_object_id")?)?
    {
        return Err(invalid(
            py,
            "Direct token creation needs the original cast source",
        ));
    }
    let descriptor = fields!(py, "stack" => spell.getattr("ref")?, "copy_source" => raw);
    let selected = call(
        py,
        SPELL_COPY,
        "resolve_event_spell_copy_source",
        (host, descriptor),
        None,
    )?;
    let values = call(
        py,
        IMMUTABLE,
        "thaw_value",
        (selected.getattr("characteristics")?,),
        None,
    )?;
    let types = call(
        py,
        "quorune.characteristic_evaluation",
        "type_parts",
        (values.get_item("type_line")?,),
        None,
    )?
    .get_item(0)?;
    let mut permanent = false;
    for kind in [
        "artifact",
        "battle",
        "creature",
        "enchantment",
        "planeswalker",
    ] {
        permanent |= types.contains(kind)?;
    }
    if !permanent
        || types.contains("instant")?
        || types.contains("sorcery")?
        || types.contains("land")?
    {
        return Err(invalid(
            py,
            "Direct token creation requires a represented permanent spell",
        ));
    }
    let captured = lookup(
        &context,
        &attr(py, SPELL_MODEL, "CAST_SPELL_TOKEN_ORACLE_CONTEXT")?,
    )?;
    let oracle = values.call_method1(
        "get",
        (
            attr(py, "quorune.entry_copy", "COPIABLE_ORACLE_FIELD")?,
            &captured,
        ),
    )?;
    let name = get(&values, "name")?;
    if [&captured, &oracle, &name]
        .into_iter()
        .any(|value| !value.get_type().is(&py.get_type::<PyString>()))
        || !truth(&captured)?
        || !truth(&oracle)?
        || !truth(&name)?
    {
        return Err(invalid(
            py,
            "Cast spell copy requires exact copiable identity values",
        ));
    }
    let object = spell.getattr("card_object_id")?;
    let annotations = fields!(py, "copied_from" => &object, "copy_overrides" => &values);
    let model = fields!(py, "oracle_id" => oracle, "printed_name" => name, "characteristics" => values,
        "annotations" => annotations);
    Ok(fields!(py, "object_id" => object, "logical_object_id" => selected.getattr("logical_object_id")?,
        "ref" => spell.getattr("ref")?, "zone" => "stack", "snapshot" => model).into_any())
}

fn current_reference<'py>(
    host: &Value<'py>,
    item: &Value<'py>,
    recipe: &Value<'py>,
    target: &Value<'py>,
    paid_attached: bool,
) -> PyResult<Value<'py>> {
    let py = host.py();
    let origin = recipe.getattr("origin")?;
    if origin.eq("event_spell")? {
        if !target.is_none() {
            return Err(invalid(
                py,
                "The original cast spell is not a selected target",
            ));
        }
        return cast_spell_reference(host, item);
    }
    if origin.eq(EVENT_OBJECT)?
        && exact_int(&recipe.getattr("exception")?.getattr("schema_version")?, 10)?
    {
        if !target.is_none() || paid_attached {
            return Err(invalid(
                py,
                "Legendary death copy requires its original occurrence reference",
            ));
        }
        return call(
            py,
            DEATH_COPY,
            "other_legendary_death_copy_reference",
            (host, item, recipe),
            None,
        );
    }
    if origin.eq(EVENT_OBJECT)? && target.is_none() {
        let key = call(
            py,
            "builtins",
            "getattr",
            (item, "semantic_key", py.None()),
            None,
        )?;
        if !key.is_none() {
            let program = lookup(&host.getattr("semantics")?, &key)?;
            if !program.is_none()
                && program.getattr("capability_dependencies")?.contains(attr(
                    py,
                    DEATH_COPY,
                    "SOURCE_DEATH_COPY_CAPABILITY",
                )?)?
            {
                return call(py, DEATH_COPY, "source_death_copy_reference", (item,), None);
            }
        }
    }
    let mut paid_ref = none(py);
    let identity = if paid_attached {
        let id = paid_identity(item, true)?;
        paid_ref = seal(item)?.getattr("qualified")?.getattr("reference")?;
        id
    } else {
        reference_identity(
            host,
            item,
            &origin,
            target,
            &recipe.getattr("attachment_kind")?,
            &recipe.getattr("attachment_type")?,
        )?
    };
    if identity.is_none() {
        if origin.eq("source_attachment")?
            || origin.eq(attr(py, RECIPE, "GRAVEYARD_TARGET_TOKEN_COPY_ORIGIN")?)?
        {
            return Ok(identity);
        }
        return Err(invalid(py, "Copy reference identity is unavailable"));
    }
    let id = identity.get_item(0)?;
    let logical = identity.get_item(1)?;
    let zone = identity.get_item(2)?;
    let card = lookup(&cards(host)?, &id)?;
    let occurrence_object = origin.eq(EVENT_OBJECT)?;
    let matches_current = !card.is_none()
        && card.getattr("logical_object_id")?.eq(&logical)?
        && card.getattr("zone")?.eq(&zone)?;
    let use_phase_out_snapshot = matches_current
        && (occurrence_object || origin.eq(attr(py, CAST_TARGET, "CAST_TARGET_COPY_ORIGIN")?)?)
        && truth(&card.getattr("phased_out")?)?;
    let value = if matches_current && !use_phase_out_snapshot {
        snapshot(host, &card)?
    } else {
        let key = reference_key(&origin, target)?;
        let context = item.getattr("context")?;
        let references = get_or(&context, COPY_REF, PyDict::new(py).as_any())?;
        let mut value = lookup(&references, &key)?;
        if origin.eq("source_attachment")?
            && map(&value)?
            && (!get(&value, "object_id")?.eq(&id)?
                || !get(&value, "logical_object_id")?.eq(&logical)?
                || !get(&value, "zone")?.eq(&zone)?)
        {
            value = none(py);
        }
        if value.is_none() && occurrence_object && !use_phase_out_snapshot {
            let context = occurrence(item)?;
            let stored = get(&context, "copiable_snapshot")?;
            if map(&stored)? {
                value = fields!(py, "object_id" => id, "logical_object_id" => logical, "ref" => context.get_item("card")?,
                    "zone" => zone, "snapshot" => stored).into_any();
            }
        }
        value
    };
    if !map(&value)?
        || !exact_fields(
            &value,
            &["object_id", "logical_object_id", "ref", "zone", "snapshot"],
        )?
        || (!paid_ref.is_none() && !paid_ref.eq(value.get_item("ref")?)?)
        || (use_phase_out_snapshot
            && (!value.get_item("ref")?.eq(card.getattr("ref")?)?
                || !map(&value.get_item("snapshot")?)?))
    {
        return Err(invalid(
            py,
            "Copy reference snapshot is unavailable or malformed",
        ));
    }
    clone_value(dict_copy(&value)?.as_any())
}

fn source_context<'py>(
    host: &Value<'py>,
    source: &Value<'py>,
    effects: &Value<'py>,
) -> PyResult<Value<'py>> {
    let py = host.py();
    let result = PyDict::new(py);
    for recipe in call(py, RECIPE, "copy_recipes", (effects,), None)?.try_iter()? {
        let recipe = recipe?;
        if !result.contains(COPY_REF)? && recipe.getattr("origin")?.eq("source")? {
            result.set_item(COPY_REF, fields!(py, "source" => snapshot(host, source)?))?;
        }
        if !result.contains(SOURCE_ID)? && truth(&recipe.getattr("source_bound_cleanup")?)? {
            result.set_item(SOURCE_ID, source.getattr("logical_object_id")?)?;
        }
    }
    Ok(result.into_any())
}

fn occurrence_flags(program: &Value<'_>) -> PyResult<(bool, bool, bool)> {
    let py = program.py();
    let effects = program.getattr("effects")?;
    Ok((
        is_entry_copy(program)?,
        truth(&call(
            py,
            PAID,
            "marks_paid_entrant_artifact_copy",
            (&effects,),
            None,
        )?)?,
        truth(&call(
            py,
            TEMPORARY,
            "represents_temporary_occurrence_copy",
            (&effects,),
            None,
        )?)?,
    ))
}

fn noncast_illusion_entry(program: &Value<'_>) -> PyResult<bool> {
    program
        .getattr("capability_dependencies")?
        .contains("token.creation.noncast_entry_illusion_copy")
}

fn occurrence_recipient(effects: &Value<'_>) -> PyResult<bool> {
    truth(&call(
        effects.py(),
        RECIPIENTS,
        "represents_occurrence_controller_copy",
        (effects,),
        None,
    )?)
}

fn trigger_context<'py>(
    host: &Value<'py>,
    program: &Value<'py>,
    event: &Value<'py>,
    context: &Value<'py>,
) -> PyResult<Value<'py>> {
    let py = host.py();
    let retained = call(
        py,
        SPELL_COPY,
        "event_spell_copy_trigger_context",
        (host, program, event, context),
        None,
    )?;
    retained.call_method1(
        "update",
        (call(
            py,
            "quorune.rules.nonmana_activation_copy",
            "retained_nonmana_activation_context",
            (host, program, event, context),
            None,
        )?,),
    )?;
    let effects = program.getattr("effects")?;
    if any_cast_target(&effects)? {
        let card = call(
            py,
            CAST_TARGET,
            "controlled_cast_copy_target",
            (host, context),
            Some(&fields!(py, "controller" => get(context, "controller")?)),
        )?;
        if !event.eq("spell.cast")? || card.is_none() {
            return Err(invalid(
                py,
                "Cast target copy lost its matching original target",
            ));
        }
        let result = PyDict::new(py);
        result.set_item(
            COPY_REF,
            fields!(py, "event_object" => snapshot(host, &card)?),
        )?;
        return Ok(result.into_any());
    }
    let (enchantment, artifact, temporary) = occurrence_flags(program)?;
    if !(enchantment
        || artifact
        || temporary
        || noncast_illusion_entry(program)?
        || occurrence_recipient(&effects)?)
    {
        return Ok(retained);
    }
    let logical = get(context, "card_object_identity")?;
    let id = if logical.get_type().is(&py.get_type::<PyString>()) {
        logical.call_method1("rpartition", ("@",))?.get_item(0)?
    } else {
        string(py, "")
    };
    let card = lookup(&cards(host)?, &id)?;
    let expected = if temporary {
        call(
            py,
            TEMPORARY,
            "temporary_occurrence_copy_event",
            (effects.get_item(0)?,),
            None,
        )?
    } else {
        string(
            py,
            if artifact {
                "artifact.enter"
            } else if enchantment {
                "permanent.enter"
            } else {
                "creature.enter"
            },
        )
    };
    if !event.eq(expected)?
        || card.is_none()
        || !card.getattr("ref")?.eq(get(context, "card")?)?
        || !card.getattr("logical_object_id")?.eq(logical)?
        || !card.getattr("zone")?.eq("battlefield")?
    {
        return Err(invalid(
            py,
            "Occurrence copy lost its original entering incarnation",
        ));
    }
    let result = dict_copy(&retained)?;
    result.set_item(
        COPY_REF,
        fields!(py, "event_object" => snapshot(host, &card)?),
    )?;
    Ok(result.into_any())
}

fn default_refs<'py>(context: &Value<'py>) -> PyResult<Value<'py>> {
    context.call_method1("setdefault", (COPY_REF, PyDict::new(context.py())))
}

fn replace_batch<'py>(host: &Value<'py>, index: usize, data: &Value<'py>) -> PyResult<()> {
    let py = host.py();
    let batch = attr(py, "quorune.trigger_batches", "PendingTriggerBatch")?
        .call_method1("from_dict", (data,))?;
    call(
        py,
        TRIGGERS,
        "replace_pending_trigger_batch",
        (host, index, batch),
        None,
    )?;
    Ok(())
}

fn retained_occurrence<'py>(
    host: &Value<'py>,
    departing: &Value<'py>,
    context: &Value<'py>,
    semantic: &Value<'py>,
    snapshots: &Bound<'py, PyDict>,
) -> PyResult<Value<'py>> {
    let py = host.py();
    let references = get(context, COPY_REF)?;
    let original = if map(&references)? {
        get(&references, EVENT_OBJECT)?
    } else {
        none(py)
    };
    if !map(&original)? {
        return Ok(none(py));
    }
    let card = lookup(departing, &get(&original, "object_id")?)?;
    if card.is_none()
        || truth(&card.getattr("phased_out")?)?
        || !card
            .getattr("logical_object_id")?
            .eq(get(&original, "logical_object_id")?)?
    {
        return Ok(none(py));
    }
    let program = if truth(semantic)? {
        lookup(&host.getattr("semantics")?, semantic)?
    } else {
        none(py)
    };
    if program.is_none() {
        return Ok(none(py));
    }
    let (enchantment, artifact, temporary) = occurrence_flags(&program)?;
    let effects = program.getattr("effects")?;
    if !(enchantment
        || artifact
        || temporary
        || noncast_illusion_entry(&program)?
        || occurrence_recipient(&effects)?
        || any_cast_target(&effects)?)
    {
        return Ok(none(py));
    }
    if !card.getattr("ref")?.eq(get(&original, "ref")?)?
        || !get(&original, "zone")?.eq("battlefield")?
    {
        return Err(invalid(
            py,
            "Occurrence copy reference changed its original incarnation",
        ));
    }
    cached_snapshot(host, &card, snapshots)
}

fn cached_snapshot<'py>(
    host: &Value<'py>,
    card: &Value<'py>,
    snapshots: &Bound<'py, PyDict>,
) -> PyResult<Value<'py>> {
    let id = card.getattr("object_id")?;
    if let Some(value) = snapshots.get_item(&id)? {
        return Ok(value);
    }
    let value = snapshot(host, card)?;
    snapshots.set_item(id, &value)?;
    Ok(value)
}

fn pin_occurrences<'py>(host: &Value<'py>, departing: &Value<'py>) -> PyResult<()> {
    let py = host.py();
    let state = host.getattr("state")?;
    let stack = state.getattr("stack")?;
    let batches = state.getattr("pending_trigger_batches")?;
    let snapshots = PyDict::new(py);
    let updates = PyDict::new(py);
    for item in stack.try_iter()? {
        let item = item?;
        let value = retained_occurrence(
            host,
            departing,
            &item.getattr("context")?,
            &item.getattr("semantic_key")?,
            &snapshots,
        )?;
        if !value.is_none() {
            updates.set_item(item.getattr("ref")?, value)?;
        }
    }
    for batch in batches.try_iter()? {
        for item in batch?.getattr("items")?.try_iter()? {
            let item = item?;
            let payload = item.getattr("payload")?;
            let context = get_or(&payload, "context", PyDict::new(py).as_any())?;
            let value = retained_occurrence(
                host,
                departing,
                &context,
                &get(&payload, "semantic_key")?,
                &snapshots,
            )?;
            if !value.is_none() {
                updates.set_item(item.getattr("ref")?, value)?;
            }
        }
    }
    if updates.is_empty() {
        return Ok(());
    }
    for item in stack.try_iter()? {
        let item = item?;
        if let Some(value) = updates.get_item(item.getattr("ref")?)? {
            item.getattr("context")?
                .get_item(COPY_REF)?
                .set_item(EVENT_OBJECT, clone_value(&value)?)?;
        }
    }
    for (index, batch) in batches.try_iter()?.enumerate() {
        let data = batch?.call_method0("to_dict")?;
        let mut changed = false;
        for group in data.get_item("groups")?.try_iter()? {
            for item in group?.get_item("items")?.try_iter()? {
                let item = item?;
                if let Some(value) = updates.get_item(item.get_item("ref")?)? {
                    item.get_item("context")?
                        .get_item(COPY_REF)?
                        .set_item(EVENT_OBJECT, clone_value(&value)?)?;
                    changed = true;
                }
            }
        }
        if changed {
            replace_batch(host, index, &data)?;
        }
    }
    Ok(())
}

fn pin_pending_attachments<'py>(host: &Value<'py>, departing: &Value<'py>) -> PyResult<()> {
    let py = host.py();
    let semantics = host.getattr("semantics")?;
    let stack_item = attr(py, "quorune.model", "StackItem")?;
    let artifact_version = attr(py, RECIPE, "ENCHANTED_ARTIFACT_COPY_VERSION")?;
    for (index, batch) in host
        .getattr("state")?
        .getattr("pending_trigger_batches")?
        .try_iter()?
        .enumerate()
    {
        let data = batch?.call_method0("to_dict")?;
        let mut changed = false;
        for group in data.get_item("groups")?.try_iter()? {
            for frame in group?.get_item("items")?.try_iter()? {
                let frame = frame?;
                let program = lookup(&semantics, &get(&frame, "semantic_key")?)?;
                if program.is_none() {
                    continue;
                }
                let effects = program.getattr("effects")?;
                let paid = effects.len()? == 1
                    && truth(&call(
                        py,
                        PAYMENT,
                        "uses_attached_copy_payment",
                        (effects.get_item(0)?,),
                        None,
                    )?)?;
                let mut artifact = false;
                for recipe in call(py, RECIPE, "copy_recipes", (&effects,), None)?.try_iter()? {
                    if recipe?.getattr("schema_version")?.eq(&artifact_version)? {
                        artifact = true;
                        break;
                    }
                }
                if !paid && !artifact {
                    continue;
                }
                let item = stack_item.call_method1("from_dict", (&frame,))?;
                let kind = string(py, if artifact { "artifact" } else { "creature" });
                let identity = attachment_identity(host, &item, "enchanted", &kind)?;
                if identity.is_none() {
                    continue;
                }
                let card = lookup(departing, &identity.get_item(0)?)?;
                if card.is_none()
                    || !identity.get_item(2)?.eq("battlefield")?
                    || !card
                        .getattr("logical_object_id")?
                        .eq(identity.get_item(1)?)?
                {
                    continue;
                }
                let context = frame.get_item("context")?;
                default_refs(&context)?.set_item("source_attachment", snapshot(host, &card)?)?;
                if paid {
                    context.set_item(COPY_PAY, observe_departure(host, &item, &card)?)?;
                }
                changed = true;
            }
        }
        if changed {
            replace_batch(host, index, &data)?;
        }
    }
    Ok(())
}

fn stack_copy_effects<'py>(program: &Value<'py>, item: &Value<'py>) -> PyResult<Value<'py>> {
    let py = item.py();
    let mut schema = call(
        py,
        "builtins",
        "getattr",
        (program, "target_schema", py.None()),
        None,
    )?;
    let effects = if truth(&call(
        py,
        "quorune.targets",
        "has_scoped_modal_targets",
        (&schema,),
        None,
    )?)? {
        if truth(&call(
            py,
            "quorune.rules.announced_x_ordered_modes",
            "uses_ordered_x_modal",
            (&schema,),
            None,
        )?)? {
            schema = call(
                py,
                "quorune.rules.announced_x_modal",
                "bind_announced_x_modal_stack_schema",
                (program, item, &schema),
                None,
            )?;
        }
        let context = item.getattr("context")?;
        let mut groups = get(&context, "target_groups")?;
        if !truth(&groups)? {
            groups = get(&context, "target_groups_current")?;
        }
        if !truth(&groups)? {
            groups = PyDict::new(py).into_any();
        }
        let options = fields!(py, "target_groups" => groups);
        call(
            py,
            "quorune.targets",
            "mode_effects",
            (schema, item.getattr("modes")?),
            Some(&options),
        )?
    } else {
        program.getattr("effects")?
    };
    call(py, RECIPE, "executable_copy_effects", (effects,), None)
}

fn pin_stack<'py>(host: &Value<'py>, departing: &Value<'py>) -> PyResult<()> {
    let py = host.py();
    let semantics = host.getattr("semantics")?;
    let fallback = attr(py, PAYMENT, "FALLBACK_FIELD")?;
    let recipe_class = attr(py, RECIPE, "TokenCopyRecipeSpec")?;
    let mut updates = Vec::new();
    for item in host.getattr("state")?.getattr("stack")?.try_iter()? {
        let item = item?;
        let key = item.getattr("semantic_key")?;
        if !truth(&key)? {
            continue;
        }
        let program = lookup(&semantics, &key)?;
        if program.is_none() {
            continue;
        }
        for effect in stack_copy_effects(&program, &item)?.try_iter()? {
            let effect = effect?;
            if truth(&call(
                py,
                "quorune.token_copy_recipient_model",
                "has_occurrence_copy_recipient",
                (&effect,),
                None,
            )?)? || cast_target(&effect)?
            {
                continue;
            }
            let recipe =
                recipe_class.call_method1("from_dict", (effect.get_item("copy_spec")?,))?;
            let origin = recipe.getattr("origin")?;
            let target = get(&effect, "_copy_target")?;
            let index = if map(&target)? {
                target.get_item("index")?
            } else {
                none(py)
            };
            let scoped = effect.contains(&fallback)?;
            let qualified = if scoped {
                paid_identity(&item, false)?
            } else {
                none(py)
            };
            let identity = if truth(&qualified)? {
                qualified
            } else {
                reference_identity(
                    host,
                    &item,
                    &origin,
                    &index,
                    &recipe.getattr("attachment_kind")?,
                    &recipe.getattr("attachment_type")?,
                )?
            };
            if identity.is_none() {
                continue;
            }
            let card = lookup(departing, &identity.get_item(0)?)?;
            if card.is_none()
                || !identity.get_item(2)?.eq("battlefield")?
                || !card
                    .getattr("logical_object_id")?
                    .eq(identity.get_item(1)?)?
            {
                continue;
            }
            let key = if index.is_none() {
                origin
            } else {
                string(py, &format!("target:{}", index.str()?.to_string_lossy()))
            };
            let observation = if scoped {
                observe_departure(host, &item, &card)?
            } else {
                none(py)
            };
            updates.push((
                item.getattr("context")?,
                key,
                snapshot(host, &card)?,
                observation,
            ));
        }
    }
    for (context, key, value, observation) in updates {
        default_refs(&context)?.set_item(key, value)?;
        if !observation.is_none() {
            context.set_item(COPY_PAY, observation)?;
        }
    }
    Ok(())
}

fn pin_departures<'py>(
    host: &Value<'py>,
    models: &Value<'py>,
    error_type: &Value<'py>,
    phased: bool,
) -> PyResult<()> {
    let py = host.py();
    let departing = PyDict::new(py);
    for card in models.try_iter()? {
        let card = card?;
        if card.getattr("zone")?.eq("battlefield")? {
            departing.set_item(card.getattr("object_id")?, card)?;
        }
    }
    if departing.is_empty() {
        return Ok(());
    }
    let run = || -> PyResult<()> {
        pin_occurrences(host, departing.as_any())?;
        call(
            py,
            OWNER,
            "_pin_grouped_graveyard_copy_departures",
            (host, &departing),
            None,
        )?;
        if phased {
            let values = tuple(
                py,
                &departing
                    .values()
                    .try_iter()?
                    .collect::<PyResult<Vec<_>>>()?,
            )?;
            call(
                py,
                "quorune.target_controller_information",
                "pin_occurrence_controller_departures",
                (host, values),
                Some(&fields!(py, "phase_out" => true)),
            )?;
        } else {
            pin_pending_attachments(host, departing.as_any())?;
            pin_stack(host, departing.as_any())?;
        }
        Ok(())
    };
    match run() {
        Err(error)
            if error.is_instance_of::<pyo3::exceptions::PyKeyError>(py)
                || error.is_instance_of::<pyo3::exceptions::PyTypeError>(py)
                || error.is_instance_of::<PyValueError>(py) =>
        {
            let message = error.value(py).str()?.to_string_lossy().into_owned();
            let wrapped = error_of(Ok(error_type.clone()), &message);
            wrapped.set_cause(py, Some(error));
            Err(wrapped)
        }
        result => result,
    }
}

fn grouped_reference_context<'py>(
    host: &Value<'py>,
    program: &Value<'py>,
    source: &Value<'py>,
    context: &Value<'py>,
) -> PyResult<Value<'py>> {
    let py = host.py();
    let result = PyDict::new(py);
    if !program.getattr("capability_dependencies")?.contains(attr(
        py,
        GRAVEYARD_ENTRY,
        "GRAVEYARD_COPY_CAPABILITY",
    )?)? {
        return Ok(result.into_any());
    }
    let options = fields!(py, "controller" => source.getattr("controller")?, "excluded_id" => source.getattr("object_id")?);
    let members = call(
        py,
        GRAVEYARD_ENTRY,
        "graveyard_copy_members",
        (context,),
        Some(&options),
    )?;
    let references = PyDict::new(py);
    let cards = cards(host)?;
    for member in members.try_iter()? {
        let member = member?;
        let card = lookup(&cards, &member.get_item("object_id")?)?;
        let id = member.get_item("identity")?;
        if card.is_none()
            || !card.getattr("logical_object_id")?.eq(&id)?
            || !card.getattr("zone")?.eq("battlefield")?
        {
            return Err(invalid(
                py,
                "An original grouped copy model is unavailable at discovery",
            ));
        }
        references.set_item(
            call(
                py,
                GRAVEYARD_ENTRY,
                "graveyard_copy_reference_key",
                (id,),
                None,
            )?,
            snapshot(host, &card)?,
        )?;
    }
    result.set_item(COPY_REF, references)?;
    Ok(result.into_any())
}

fn named_reference<'py>(
    host: &Value<'py>,
    item: &Value<'py>,
    key: &Value<'py>,
) -> PyResult<Value<'py>> {
    let py = host.py();
    let context = dict_copy(&item.getattr("context")?)?;
    let references = get_or(context.as_any(), COPY_REF, PyDict::new(py).as_any())?;
    let original = lookup(&references, key)?;
    if !map(&original)?
        || !get(&original, "zone")?.eq("battlefield")?
        || !key.eq(call(
            py,
            GRAVEYARD_ENTRY,
            "graveyard_copy_reference_key",
            (get(&original, "logical_object_id")?.str()?,),
            None,
        )?)?
    {
        return Err(invalid(
            py,
            "A selected copy requires its original battlefield incarnation",
        ));
    }
    context.set_item(COPY_REF, fields!(py, "event_object" => original))?;
    let view = replace(item, &fields!(py, "context" => context))?;
    let recipe = call(py, RECIPE, "TokenCopyRecipeSpec", (EVENT_OBJECT,), None)?;
    current_reference(host, &view, &recipe, &none(py), false)
}

fn grouped_departure<'py>(
    host: &Value<'py>,
    departing: &Value<'py>,
    context: &Value<'py>,
    snapshots: &Bound<'py, PyDict>,
) -> PyResult<Value<'py>> {
    let py = host.py();
    let references = get(context, COPY_REF)?;
    if !map(&references)? {
        return Ok(none(py));
    }
    let prefix = attr(py, GRAVEYARD_ENTRY, "GRAVEYARD_COPY_REF_PREFIX")?;
    let mut updated = false;
    let result = dict_copy(&references)?;
    for (key, model) in dict_copy(&references)?.iter() {
        if !truth(&key.call_method1("startswith", (&prefix,))?)? {
            continue;
        }
        let card = lookup(departing, &model.get_item("object_id")?)?;
        if card.is_none()
            || truth(&card.getattr("phased_out")?)?
            || !card
                .getattr("logical_object_id")?
                .eq(model.get_item("logical_object_id")?)?
        {
            continue;
        }
        if !card.getattr("ref")?.eq(model.get_item("ref")?)?
            || !model.get_item("zone")?.eq("battlefield")?
        {
            return Err(invalid(
                py,
                "A grouped copy model lost its original reference",
            ));
        }
        result.set_item(key, cached_snapshot(host, &card, snapshots)?)?;
        updated = true;
    }
    Ok(if updated { result.into_any() } else { none(py) })
}

#[pyclass(module = "_quorune_rules_native")]
pub struct TokenCopyReferences;

#[pymethods]
impl TokenCopyReferences {
    #[staticmethod]
    fn capture_snapshot<'py>(host: &Value<'py>, card: &Value<'py>) -> PyResult<Value<'py>> {
        capture_snapshot(host, card)
    }
    #[staticmethod]
    fn source_context<'py>(
        host: &Value<'py>,
        source: &Value<'py>,
        effects: &Value<'py>,
    ) -> PyResult<Value<'py>> {
        source_context(host, source, effects)
    }

    #[staticmethod]
    fn trigger_context<'py>(
        host: &Value<'py>,
        program: &Value<'py>,
        event: &Value<'py>,
        context: &Value<'py>,
    ) -> PyResult<Value<'py>> {
        trigger_context(host, program, event, context)
    }

    #[staticmethod]
    fn attachment_identity<'py>(
        host: &Value<'py>,
        item: &Value<'py>,
        attachment_kind: &str,
        attachment_type: &Value<'py>,
    ) -> PyResult<Value<'py>> {
        attachment_identity(host, item, attachment_kind, attachment_type)
    }

    #[staticmethod]
    fn bind_payment<'py>(
        host: &Value<'py>,
        item: &Value<'py>,
        raw: &Value<'py>,
    ) -> PyResult<Value<'py>> {
        bind_payment(host, item, raw)
    }

    #[staticmethod]
    fn reference<'py>(
        host: &Value<'py>,
        item: &Value<'py>,
        recipe: &Value<'py>,
        index: &Value<'py>,
        paid: bool,
    ) -> PyResult<Value<'py>> {
        current_reference(host, item, recipe, index, paid)
    }

    #[staticmethod]
    fn pin<'py>(
        host: &Value<'py>,
        cards: &Value<'py>,
        error_type: &Value<'py>,
        phased: bool,
    ) -> PyResult<()> {
        pin_departures(host, cards, error_type, phased)
    }

    #[staticmethod]
    fn group_context<'py>(
        host: &Value<'py>,
        program: &Value<'py>,
        source: &Value<'py>,
        context: &Value<'py>,
    ) -> PyResult<Value<'py>> {
        grouped_reference_context(host, program, source, context)
    }

    #[staticmethod]
    fn named_reference<'py>(
        host: &Value<'py>,
        item: &Value<'py>,
        key: &Value<'py>,
    ) -> PyResult<Value<'py>> {
        named_reference(host, item, key)
    }

    #[staticmethod]
    fn grouped_departure<'py>(
        host: &Value<'py>,
        departing: &Value<'py>,
        context: &Value<'py>,
        snapshots: &Bound<'py, PyDict>,
    ) -> PyResult<Value<'py>> {
        grouped_departure(host, departing, context, snapshots)
    }

    #[staticmethod]
    fn validate_departure(
        identity: &Value<'_>,
        controller: &Value<'_>,
        creature: &Value<'_>,
    ) -> PyResult<()> {
        let py = identity.py();
        if !identity.is_instance(&attr(py, ATTACH, "AttachmentObjectIdentity")?)?
            || !controller.get_type().is(&py.get_type::<PyString>())
            || !truth(controller)?
            || truth(&controller.call_method1("startswith", ("$",))?)?
            || !creature.get_type().is(&py.get_type::<PyBool>())
        {
            return Err(validation(
                "Attachment departure needs a closed public creature and controller observation",
            ));
        }
        Ok(())
    }

    #[staticmethod]
    fn unpack_departure<'py>(raw: &Value<'py>) -> PyResult<Value<'py>> {
        if !map(raw)? || !exact_fields(raw, &["identity", "controller", "creature"])? {
            return Err(validation(
                "Attachment departure observation fields changed",
            ));
        }
        let identity = attr(raw.py(), ATTACH, "AttachmentObjectIdentity")?
            .call_method1("from_dict", (raw.get_item("identity")?,))?;
        tuple(
            raw.py(),
            &[
                identity,
                raw.get_item("controller")?,
                raw.get_item("creature")?,
            ],
        )
    }

    #[staticmethod]
    fn unpack_seal<'py>(item: &Value<'py>) -> PyResult<Value<'py>> {
        let py = item.py();
        let ctx = item.getattr("context")?;
        let raw = get(&ctx, COPY_PAY)?;
        if raw.is_none() && !ctx.contains(COPY_PAY)? {
            return tuple(py, &[none(py), none(py)]);
        }
        if !map(&raw)?
            || !exact_fields(&raw, &["schema_version", "qualified", "departure"])?
            || !exact_int(&raw.get_item("schema_version")?, 1)?
        {
            return Err(validation(
                "Attached copy seal has a closed version-one schema",
            ));
        }
        let mut qualified = raw.get_item("qualified")?;
        if !qualified.is_none() {
            qualified = attr(py, ATTACH, "AttachmentObjectIdentity")?
                .call_method1("from_dict", (qualified,))?;
        }
        let mut departure = raw.get_item("departure")?;
        if !departure.is_none() {
            departure = attr(py, OWNER, "_DepartedAttachmentModel")?
                .call_method1("from_dict", (departure,))?;
        }
        tuple(py, &[qualified, departure])
    }
}
