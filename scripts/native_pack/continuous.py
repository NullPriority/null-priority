"""Lower source-bound additive continuous modifiers into the shared native predicate."""

from quorune.characteristic_evaluation import type_parts
from quorune.object_predicate import ObjectQuerySpec

from .context import COLORS, PackError
from .predicates import lower_object_predicate
from .quantities import (
    lower_conditional_receiver,
    lower_modifier_keywords,
    lower_public_condition,
    lower_public_query,
    lower_quantified_modifier,
)


_EVENT = "characteristics.evaluate"
_CONTINUOUS = "continuous"
_ANTHEM = "continuous.anthem.fixed-query.v2"
_ATTACHED = "continuous.attached.fixed-characteristics.v1"
_PAIRED = "continuous.soulbond.paired-grant.v1"
_CONDITIONAL = "continuous.characteristics.fixed-public-state.v1"
_CONDITIONAL_V2 = "continuous.characteristics.fixed-public-state.v2"
_CONDITIONAL_GRANT_CAPABILITY = "continuous.ability.fixed_public_state_grant"
_FIXED_QUERY_GRANT = "continuous.characteristics.fixed-query-grant.v1"
_KEYWORD_GRANT = "continuous.ability.fixed_query_keyword_grant"
_KEYWORD_GRANT_HANDLER = "continuous.ability.fixed-query-keyword-grant.v1"
_FIXED_QUERY_PROTECTION_GRANT = "continuous.ability.fixed-query-protection-grant.v2"
_FIXED_QUERY_ABILITY_GRANT = "continuous.ability.fixed-query-grant.v1"
_CHOSEN_DESIGNATION = "continuous.characteristics.chosen-designation.v1"
_SELF_QUERY_MODIFIER = "ability.static.query-characteristic-modifier.v1"
_LEVELER_BANDS = "continuous.characteristics.leveler-bands.v1"
_COMPONENT_SCOPE = "ability.static.component-scope.v1"
_UNLIMITED_HAND_SIZE = "rule.cleanup.no-maximum-hand-size.v1"
_PRINTED_PROTECTION = "ability.static.protection.v1"
_BARE_CREATURE = ObjectQuerySpec(zones=("battlefield",), types_all=("creature",)).to_dict()
_CONTROLLER = {
    "any": "any",
    "source_controller": "context_controller",
    "source_opponents": "opponent",
}
_ATTACHMENT_DEFAULTS = {
    "add_rules_text": [],
    "base_power": None,
    "base_toughness": None,
    "color_operations": [],
    "quantity": None,
    "quantity_power": 0,
    "quantity_toughness": 0,
    "remove_abilities": [],
    "remove_all_abilities": False,
    "type_operations": [],
}
_ATTACHMENT_MODIFIER_FIELDS = (
    *_ATTACHMENT_DEFAULTS,
    "add_abilities",
    "add_ability_fragments",
    "power",
    "toughness",
)
_QUERY_MODIFIER_V1_FIELDS = (
    "schema_version",
    "quantity",
    "calculation",
    "power",
    "toughness",
    "minimum_count",
    "add_abilities",
)
_FIXED_QUERY_TARGET_FIELDS = (
    "kind",
    "target_controller",
    "exclude_source",
    "types_all",
    "predicate",
)


def _fixed_i32(value):
    return type(value) is int and -(2**31) <= value < 2**31


def _fields(value, names):
    return isinstance(value, dict) and value.keys() == set(names)


def _require_static_shell(ability, *, event=_EVENT):
    if (
        ability.event != event
        or ability.active_zone != "battlefield"
        or ability.effects
        or ability.destination is not None
        or ability.event_condition is not None
        or ability.target_schema is not None
        or ability.cost_schema is not None
        or ability.trigger_limit is not None
    ):
        raise PackError("unsupported continuous source scope or additional semantic operands")


def _require_handler(handler, handler_id, schema_version, event, fields):
    if (
        not _fields(handler, fields)
        or handler["handler_id"] != handler_id
        or type(handler["schema_version"]) is not int
        or handler["schema_version"] != schema_version
        or handler["event"] != event
    ):
        raise PackError(f"unsupported continuous handler envelope for {handler_id}")


def _require_capabilities(ability, *required):
    missing = [cap for cap in required if cap not in ability.capability_dependencies]
    if missing:
        raise PackError(f"continuous descriptor lacks required capabilities: {missing}")


def _source_face_types(context):
    face = context.current_face
    if face is None:
        raise PackError("continuous source requires its verified printed face")
    return type_parts(face.type_line)


def _modifier(power, toughness, keywords, *, protection=()):
    if not _fixed_i32(power) or not _fixed_i32(toughness) or not (power or toughness or keywords or protection):
        raise PackError("continuous modifier requires a fixed nonempty stat or keyword change")
    return {"power": power, "toughness": toughness, "keywords": keywords}


def _bare_creature_recipients(kind):
    return {"kind": kind, "predicate": lower_object_predicate(_BARE_CREATURE)}


def _source_recipients():
    return {
        "kind": "source_object",
        "predicate": lower_object_predicate(ObjectQuerySpec(zones=("battlefield",)).to_dict()),
    }


def _creature_receivers(context, condition, *, kind="battlefield", allow_token=False):
    if (not _fields(condition, ("target_controller", "predicate", "exclude_source"))
            or type(condition["target_controller"]) is not str
            or condition["target_controller"] not in _CONTROLLER
            or type(condition["exclude_source"]) is not bool):
        raise PackError("unsupported fixed-query continuous recipient")
    controller = _CONTROLLER[condition["target_controller"]]
    if context.schema_version >= 3:
        predicate, guard = lower_conditional_receiver(
            condition["predicate"], controller=controller, exclude_source=condition["exclude_source"],
            schema_version=context.schema_version, allow_token=allow_token,
        )
    else:
        predicate = lower_object_predicate(
            condition["predicate"], zones=["battlefield"], controller=controller,
            exclude_source=condition["exclude_source"],
        )
        guard = None
    if (predicate.get("power") is not None
            or ("creature" not in predicate.get("types_all", ())
                and predicate.get("types_any") != ["creature"])):
        raise PackError("fixed modifier needs an earlier-stage creature predicate")
    return {"kind": kind, "predicate": predicate}, guard


def _lower_fixed_query_modifier(
    context,
    ability,
    condition,
    *,
    power=0,
    toughness=0,
    keywords=(),
    protection=(),
    kind="battlefield",
    allow_token=False,
    extra_condition=None,
):
    """Shared builder for fixed-query anthems, keyword/protection grants, and public-state targets."""
    if power or toughness:
        _require_capabilities(ability, "continuous.power_toughness.fixed_anthem")
    receivers, guard = _creature_receivers(context, condition, kind=kind, allow_token=allow_token)
    if extra_condition is not None and guard is not None:
        raise PackError("fixed-query modifier carries both a recipient guard and an outer public condition")
    effective_condition = extra_condition if extra_condition is not None else guard
    return _envelope(
        receivers,
        _modifier(power, toughness, list(keywords), protection=protection),
        condition=effective_condition,
        protection=protection,
    )


def _lower_fixed_query_target(context, ability, target, *, required_controller=None, require_exclude_source=None):
    if not _fields(target, _FIXED_QUERY_TARGET_FIELDS) or target["kind"] != "fixed_query":
        raise PackError("unsupported fixed-query public-state target")
    if required_controller is not None and target["target_controller"] != required_controller:
        raise PackError("conditional fixed-query target lost its required controller scope")
    if require_exclude_source is not None and target["exclude_source"] is not require_exclude_source:
        raise PackError("conditional fixed-query target lost its source exclusion")
    if target["types_all"] != []:
        raise PackError("conditional fixed-query target carries unsupported outer types_all")
    return {key: target[key] for key in ("target_controller", "predicate", "exclude_source")}


def _anthem(context, ability, condition, modifier, *, kind="battlefield"):
    if not _fields(modifier, ("power", "toughness")):
        raise PackError("unsupported fixed-query anthem descriptor")
    return _lower_fixed_query_modifier(
        context, ability, condition, power=modifier["power"], toughness=modifier["toughness"], kind=kind,
    )


def _fixed_query_grant(context, ability, handler):
    modifier = handler["modifier"]
    handler_id = handler["handler_id"]
    if handler_id == _FIXED_QUERY_PROTECTION_GRANT:
        if (context.schema_version < 4
                or not _fields(modifier, ("add_abilities", "add_ability_fragments"))):
            raise PackError("unsupported fixed-query protection grant descriptor")
        _require_capabilities(ability, _KEYWORD_GRANT)
        keywords, protection = _attached_grants(modifier, schema_version=context.schema_version)
        if not protection and not keywords:
            raise PackError("fixed-query protection grant has no keywords or protection qualities")
        return _lower_fixed_query_modifier(
            context, ability, handler["condition"], keywords=keywords, protection=protection, allow_token=True,
        )
    keyword_only = handler_id == _KEYWORD_GRANT_HANDLER
    fields = ("add_abilities",) if keyword_only else ("add_abilities", "power", "toughness")
    if not _fields(modifier, fields):
        raise PackError("unsupported fixed-query characteristic grant")
    _require_capabilities(ability, _KEYWORD_GRANT)
    keywords = lower_modifier_keywords(modifier["add_abilities"], schema_version=context.schema_version)
    if not keywords:
        raise PackError("fixed-query characteristic grant has no keywords")
    return _lower_fixed_query_modifier(
        context,
        ability,
        handler["condition"],
        power=modifier.get("power", 0),
        toughness=modifier.get("toughness", 0),
        keywords=keywords,
        allow_token=True,
    )


def _chosen_anthem(context, ability, handler):
    _require_handler(handler, _CHOSEN_DESIGNATION, 1, _EVENT, ("handler_id", "schema_version", "event", "designation", "body"))
    if handler["designation"] != "color":
        raise PackError("unsupported chosen designation scope")
    _require_capabilities(ability, "continuous.characteristics.chosen_designation")
    body = handler["body"]
    _require_handler(body, _ANTHEM, 2, _EVENT, ("handler_id", "schema_version", "event", "condition", "modifier"))
    return _anthem(context, ability, body["condition"], body["modifier"], kind="battlefield_of_chosen_color")


def _unlimited_hand_size(ability, handler):
    if (not _fields(handler, ("handler_id", "schema_version", "event", "spec"))
            or not _fields(handler["spec"], ("schema_version",))
            or type(handler["spec"]["schema_version"]) is not int or handler["spec"]["schema_version"] != 1):
        raise PackError("unlimited hand size requires its exact continuous source")
    _require_capabilities(ability, "hand.cleanup.no_maximum")
    return {"kind": "unlimited_hand_size"}


def _envelope(recipients, modifier, *, condition=None, quantity=None, protection=(), form=None, hexproof_from=()):
    base = {"recipients": recipients, "modifier": modifier}
    if condition is None and quantity is None and not protection and form is None and not hexproof_from:
        return {"kind": "continuous", "modifier": base}
    qualified = {"base": base}
    if condition is not None:
        qualified["condition"] = condition
    if quantity is not None:
        qualified["quantity"] = quantity
    if protection:
        qualified["protection"] = list(protection) if not isinstance(protection, list) else protection
    if form is not None:
        qualified["form"] = form
    if hexproof_from:
        qualified["hexproof_from"] = hexproof_from
    return {"kind": "qualified_continuous", "modifier": qualified}


def _protection_quality(fragment):
    if not _fields(fragment, ("kind", "value")) or fragment["kind"] != "protection":
        raise PackError("unsupported continuous granted ability fragment")
    value = fragment["value"]
    if _fields(value, ("quality", "quality_kind", "schema_version")):
        if type(value["schema_version"]) is int and value["schema_version"] == 1:
            quality = value["quality"]
            if value["quality_kind"] == "card_type" and quality == "creature":
                return {"kind": "creature"}
            if value["quality_kind"] == "color" and type(quality) is str and quality in COLORS and quality != "C":
                return {"kind": "color", "color": COLORS[quality]}
    if (_fields(value, ("quality", "quality_kind", "schema_version", "source_predicate"))
            and value["quality"] is None and value["quality_kind"] == "predicate"
            and type(value["schema_version"]) is int and value["schema_version"] == 2
            and value["source_predicate"] == {
                "color_count": "multicolored", "excluded_subtypes": [], "minimum_mana_value": None,
                "subtypes_all": [], "supertypes_all": [], "types_all": [],
            }):
        return {"kind": "multicolored"}
    raise PackError("protection quality is outside the fixed native source predicates")


def _attached_grants(modifier, *, schema_version):
    keywords = modifier["add_abilities"]
    fragments = modifier["add_ability_fragments"]
    if type(keywords) is not list or type(fragments) is not list:
        raise PackError("continuous grant requires typed keywords and ability fragments")
    protection = []
    if fragments or "Protection" in keywords:
        if schema_version < 4 or keywords.count("Protection") != 1 or not fragments:
            raise PackError("continuous protection marker must match a typed V4 grant")
        for fragment in fragments:
            quality = _protection_quality(fragment)
            if quality in protection:
                raise PackError("continuous grant repeats a protection quality")
            protection.append(quality)
        keywords = [keyword for keyword in keywords if keyword != "Protection"]
    return lower_modifier_keywords(keywords, schema_version=schema_version), protection


def _attached_source(context):
    card_types, subtypes, _ = _source_face_types(context)
    equipment = "artifact" in card_types and "equipment" in subtypes
    aura = context.schema_version >= 3 and "enchantment" in card_types and "aura" in subtypes
    return equipment or aura


def _single_subtype(operand, op):
    if (not _fields(operand, ("field", "op", "values"))
            or operand["field"] != "subtypes" or operand["op"] != op
            or type(operand["values"]) is not list or len(operand["values"]) != 1):
        raise PackError("attached form needs one explicit creature subtype")
    (value,) = operand["values"]
    if type(value) is not str or not value or value != value.strip():
        raise PackError("unsupported attached creature subtype")
    return value.casefold()


def _attached_form(context, recipients, modifier):
    types, subtypes, _ = _source_face_types(context)
    if ("enchantment" not in types or "aura" not in subtypes
            or not _fields(modifier, _ATTACHMENT_MODIFIER_FIELDS)
            or modifier["quantity"] is not None):
        raise PackError("earlier form needs its exact authored Aura and modifier envelope")
    variable = {"base_power", "base_toughness", "color_operations", "remove_all_abilities", "type_operations"}
    if any(type(modifier[key]) is not type(value) or modifier[key] != value
           for key, value in _ATTACHMENT_DEFAULTS.items() if key not in variable):
        raise PackError("attached form carries additional unsupported modifier operands")
    type_ops = modifier["type_operations"]
    colors = modifier["color_operations"]
    if type(type_ops) is not list or type(colors) is not list:
        raise PackError("attached form requires its ordered operations")
    if (len(type_ops) == 1 and modifier["remove_all_abilities"] is False and not colors
            and modifier["base_power"] is None and modifier["base_toughness"] is None):
        subtype = _single_subtype(type_ops[0], "add_types")
        keywords, protection = _attached_grants(modifier, schema_version=context.schema_version)
        return _envelope(
            recipients, _modifier(modifier["power"], modifier["toughness"], keywords, protection=protection),
            protection=protection, form={"kind": "add_creature_subtype", "subtype": subtype},
        )
    if (len(type_ops) != 2 or type_ops[0] != {"field": "card_types", "op": "set_types", "values": ["Creature"]}
            or modifier["remove_all_abilities"] is not True or not _fixed_i32(modifier["base_power"])
            or not _fixed_i32(modifier["base_toughness"]) or modifier["add_abilities"] != []
            or modifier["add_ability_fragments"] != [] or not _fixed_i32(modifier["power"])
            or not _fixed_i32(modifier["toughness"]) or modifier["power"] != 0 or modifier["toughness"] != 0):
        raise PackError("unsupported attached creature replacement form")
    form = {"kind": "creature_form", "subtype": _single_subtype(type_ops[1], "set_types"),
            "base_power": modifier["base_power"], "base_toughness": modifier["base_toughness"]}
    if colors:
        if (len(colors) != 1 or not _fields(colors[0], ("op", "values"))
                or colors[0]["op"] != "set_colors" or type(colors[0]["values"]) is not list
                or len(colors[0]["values"]) != 1 or not isinstance(colors[0]["values"][0], str)
                or colors[0]["values"][0] not in ("W", "U", "B", "R", "G")):
            raise PackError("attached form needs at most one supported color setting")
        form["color"] = COLORS[colors[0]["values"][0]]
    return _envelope(recipients, {"power": 0, "toughness": 0, "keywords": []}, form=form)


def _lower_attached_like(
    context,
    ability,
    handler,
    *,
    expected_relation,
    required_caps,
    recipient_kind,
    allow_quantity=False,
    allow_form=False,
    allow_protection=False,
):
    """Shared builder for attached-object and soulbond-paired continuous modifiers."""
    _require_capabilities(ability, *required_caps)
    if handler["condition"] != {"relation": expected_relation, "types_all": ["creature"]}:
        raise PackError(f"unsupported recipient relation for {recipient_kind}")
    recipients = _bare_creature_recipients(recipient_kind)
    modifier = handler["modifier"]
    if allow_quantity and context.schema_version >= 3 and isinstance(modifier, dict) and modifier.get("quantity") is not None:
        raw_qty = modifier["quantity"]
        if isinstance(raw_qty, dict) and raw_qty.get("counter_name") is not None:
            raise PackError(
                f"attached source-counter quantity {raw_qty.get('counter_name')!r} requires V6 counter-scaled wire lowering"
            )
        base, quantity = lower_quantified_modifier(handler, schema_version=context.schema_version)
        return _envelope(recipients, base, quantity=quantity)
    if allow_form and context.schema_version >= 6 and isinstance(modifier, dict) and (
        modifier.get("type_operations") or modifier.get("remove_all_abilities") is True
    ):
        return _attached_form(context, recipients, modifier)
    if (not _fields(modifier, _ATTACHMENT_MODIFIER_FIELDS)
            or any(type(modifier[key]) is not type(value) or modifier[key] != value
                   for key, value in _ATTACHMENT_DEFAULTS.items())):
        raise PackError(f"unsupported additional modifier fields for {recipient_kind}")
    if allow_protection:
        fragments = modifier["add_ability_fragments"]
        if isinstance(fragments, list) and fragments:
            fragment_kinds = sorted({fragment.get("kind") for fragment in fragments if isinstance(fragment, dict)})
            if fragment_kinds != ["protection"]:
                raise PackError(
                    f"attached granted ability fragments {fragment_kinds!r} require V6 granted-ability wire lowering"
                )
        keywords, protection = _attached_grants(modifier, schema_version=context.schema_version)
    else:
        if modifier["add_ability_fragments"] != []:
            raise PackError(f"unsupported granted ability fragments for {recipient_kind}")
        keywords = lower_modifier_keywords(modifier["add_abilities"], schema_version=context.schema_version)
        protection = ()
    return _envelope(
        recipients,
        _modifier(modifier["power"], modifier["toughness"], keywords, protection=protection),
        protection=protection,
    )


def _attachment(context, ability, handler):
    if not _attached_source(context):
        raise PackError("unsupported attached characteristic descriptor or attachment form")
    return _lower_attached_like(
        context,
        ability,
        handler,
        expected_relation="source_attached_object",
        required_caps=("continuous.attached.fixed_characteristics",),
        recipient_kind="attached_object",
        allow_quantity=True,
        allow_form=True,
        allow_protection=True,
    )


def _paired(context, ability, handler):
    if context.schema_version < 6:
        raise PackError("unsupported paired characteristic grant")
    return _lower_attached_like(
        context,
        ability,
        handler,
        expected_relation="source_pair",
        required_caps=("continuous.soulbond.paired_grant", "pairing.soulbond"),
        recipient_kind="soulbond_pair",
    )


def _lower_conditional_target(context, ability, target, modifier, condition_raw):
    attached = {"exclude_source": False, "kind": "attached", "predicate": None,
                "target_controller": None, "types_all": ["creature"]}
    source = {"exclude_source": False, "kind": "source", "predicate": None,
              "target_controller": None, "types_all": []}
    if not _fields(modifier, ("add_abilities", "power", "toughness")):
        raise PackError("unsupported continuous public condition or modifier")
    keywords = lower_modifier_keywords(modifier["add_abilities"], schema_version=context.schema_version)
    if target == source:
        types, _, _ = _source_face_types(context)
        if "creature" not in types:
            raise PackError("source-scoped public modifier requires a creature source")
        condition = lower_public_condition(condition_raw, schema_version=context.schema_version)
        return _envelope(
            _bare_creature_recipients("source_object"),
            _modifier(modifier["power"], modifier["toughness"], keywords),
            condition=condition,
        )
    if context.schema_version >= 5 and target == attached:
        if not _attached_source(context):
            raise PackError("recipient-scoped public modifier needs an admitted attachment source")
        _require_capabilities(ability, "continuous.attached.fixed_characteristics")
        condition = lower_public_condition(
            condition_raw, schema_version=context.schema_version, attached_recipient=True,
        )
        return _envelope(
            _bare_creature_recipients("attached_object"),
            _modifier(modifier["power"], modifier["toughness"], keywords),
            condition=condition,
        )
    if context.schema_version >= 6 and isinstance(target, dict) and target.get("kind") == "fixed_query":
        query = _lower_fixed_query_target(context, ability, target)
        condition = lower_public_condition(condition_raw, schema_version=context.schema_version)
        if keywords:
            _require_capabilities(ability, _KEYWORD_GRANT)
        return _lower_fixed_query_modifier(
            context,
            ability,
            query,
            power=modifier["power"],
            toughness=modifier["toughness"],
            keywords=keywords,
            allow_token=True,
            extra_condition=condition,
        )
    raise PackError("unsupported public-state recipient domain")


def _conditional(context, ability, handler):
    if not _fields(handler, ("handler_id", "schema_version", "event", "source_condition", "target", "modifier")):
        raise PackError("unsupported continuous public condition or modifier")
    _require_capabilities(ability, "continuous.characteristics.fixed_public_state")
    return _lower_conditional_target(
        context, ability, handler["target"], handler["modifier"], handler["source_condition"],
    )


def _conditional_group(context, ability):
    """Keep the verified components of one authored continuous ability together."""
    if context.schema_version < 6:
        raise PackError("unsupported continuous source scope or recipient group")
    _require_capabilities(ability, "continuous.characteristics.conditional_recipients")
    roles = set()
    modifiers = []
    for component in ability.handlers:
        _require_handler(
            component,
            _CONDITIONAL,
            1,
            _EVENT,
            ("handler_id", "schema_version", "event", "source_condition", "target", "modifier", "recipient"),
        )
        declared = component["recipient"]
        if (not _fields(declared, ("role", "schema_version"))
                or type(declared["schema_version"]) is not int or declared["schema_version"] != 1
                or type(declared["role"]) is not str or declared["role"] in roles):
            raise PackError("conditional group does not identify its distinct recipient roles")
        role = declared["role"]
        roles.add(role)
        if role == "source":
            child = {key: value for key, value in component.items() if key != "recipient"}
            if not _fields(child["target"], _FIXED_QUERY_TARGET_FIELDS) or child["target"]["kind"] != "source":
                raise PackError("conditional group source role does not bind the source")
            modifiers.append(_conditional(context, ability, child)["modifier"])
            continue
        if role != "other_creatures":
            raise PackError("unsupported conditional modifier recipient role")
        query = _lower_fixed_query_target(
            context,
            ability,
            component["target"],
            required_controller="source_controller",
            require_exclude_source=True,
        )
        modifier = component["modifier"]
        if not _fields(modifier, ("add_abilities", "power", "toughness")):
            raise PackError("conditional group carries an additional recipient or stat operand")
        keywords = lower_modifier_keywords(modifier["add_abilities"], schema_version=context.schema_version)
        condition = lower_public_condition(component["source_condition"], schema_version=context.schema_version)
        modifiers.append(_lower_fixed_query_modifier(
            context,
            ability,
            query,
            power=modifier["power"],
            toughness=modifier["toughness"],
            keywords=keywords,
            extra_condition=condition,
        )["modifier"])
    if roles != {"source", "other_creatures"}:
        raise PackError("conditional group needs every declared source and other-creatures component")
    return {"kind": "qualified_continuous_group", "modifiers": modifiers}


def lower_printed_protection(context, ability):
    """Lower the fixed intrinsic qualities, leaving sibling printed keywords to their owner."""
    if context.schema_version < 4 or ability.event != _CONTINUOUS:
        return None
    handlers = ability.handlers
    if not any(isinstance(handler, dict) and handler.get("handler_id") == _PRINTED_PROTECTION for handler in handlers):
        return None
    _require_static_shell(ability, event=_CONTINUOUS)
    _require_capabilities(ability, "protection.typed.debt")
    protection = []
    for handler in handlers:
        _require_handler(handler, _PRINTED_PROTECTION, 1, _CONTINUOUS, ("event", "fragment", "handler_id", "schema_version"))
        quality = _protection_quality(handler["fragment"])
        if quality in protection:
            raise PackError("printed protection repeats a protection quality")
        protection.append(quality)
    return _envelope(_source_recipients(), _modifier(0, 0, [], protection=protection), protection=protection)


def lower_printed_qualified_hexproof(context, ability):
    """Read the compiler-bound printed color qualification, without erasing other rules text."""
    if (context.schema_version < 6 or ability.event != _CONTINUOUS
            or "target.protection.hexproof_qualified" not in ability.capability_dependencies):
        return None
    _require_static_shell(ability, event=_CONTINUOUS)
    if ability.handlers or ability.provenance.get("template_id") != "printed-keyword-list-v1":
        raise PackError("qualified hexproof requires its exact battlefield printed source")
    face = context.current_face
    span = ability.provenance.get("source_span") or {}
    start, end = span.get("start"), span.get("end")
    if (face is None or type(start) is not int or type(end) is not int
            or not 0 <= start < end <= len(face.oracle_text)):
        raise PackError("qualified hexproof requires its verified printed span")
    clause = " ".join(face.oracle_text[start:end].casefold().split())
    colors = {f"hexproof from {name}": name for symbol, name in COLORS.items() if symbol != "C"}
    coverage = set(ability.coverage) - {"generated_oracle_ir", "activated_ability"}
    if clause not in colors or coverage != {clause}:
        raise PackError("unsupported or incomplete printed hexproof qualification")
    return _envelope(_source_recipients(), {"power": 0, "toughness": 0, "keywords": []}, hexproof_from=[colors[clause]])


def lower_self_query_characteristic_modifier(context, ability):
    """Lower ``ability.static.query-characteristic-modifier.v1`` (self query P/T & keyword grants).

    Handles ``continuous-self-query-characteristics-v1`` schema-v1 descriptors
    for both ``fixed_if_threshold`` (gated via ``quantity_at_least``) and
    ``per_matching_object`` (scaled via ``QuantityModifier``) on a creature source.
    Fails closed for turn-scoped v2 modifiers or non-battlefield quantity domains.
    """
    if context.schema_version < 3 or ability.event != _CONTINUOUS:
        return None
    handlers = ability.handlers
    if not any(isinstance(handler, dict) and handler.get("handler_id") == _SELF_QUERY_MODIFIER for handler in handlers):
        return None
    _require_static_shell(ability, event=_CONTINUOUS)
    if len(handlers) != 1:
        raise PackError("self query characteristic modifier requires a single handler")
    handler = handlers[0]
    _require_handler(handler, _SELF_QUERY_MODIFIER, 1, _CONTINUOUS, ("event", "fragment", "handler_id", "schema_version"))
    _require_capabilities(ability, "continuous.characteristics.query_count_modifier")
    fragment = handler["fragment"]
    if not _fields(fragment, ("kind", "value")) or fragment["kind"] != "query_characteristic_modifier":
        raise PackError("unsupported self query characteristic modifier fragment")
    value = fragment["value"]
    if not _fields(value, _QUERY_MODIFIER_V1_FIELDS) or type(value["schema_version"]) is not int or value["schema_version"] != 1:
        raise PackError("unsupported self query characteristic modifier schema version or fields")
    types, _, _ = _source_face_types(context)
    if "creature" not in types:
        raise PackError("self query characteristic modifier requires a creature source")
    calculation = value["calculation"]
    minimum_count = value["minimum_count"]
    power, toughness = value["power"], value["toughness"]
    if not _fixed_i32(power) or not _fixed_i32(toughness) or type(minimum_count) is not int or minimum_count < 0:
        raise PackError("self query characteristic modifier carries out-of-range numeric operands")
    quantity = lower_public_query(value["quantity"], schema_version=context.schema_version)
    if quantity["predicate"].get("power") is not None:
        raise PackError("self query characteristic modifier cannot recurse through completed P/T")
    keywords = lower_modifier_keywords(value["add_abilities"], schema_version=context.schema_version)
    recipients = _bare_creature_recipients("source_object")
    if calculation == "fixed_if_threshold":
        if minimum_count <= 0:
            raise PackError("threshold self query modifier requires a positive minimum_count")
        condition = {"kind": "quantity_at_least", "subject": "source", "quantity": quantity, "minimum": minimum_count}
        return _envelope(recipients, _modifier(power, toughness, keywords), condition=condition)
    if calculation == "per_matching_object":
        if minimum_count != 0 or not (power or toughness):
            raise PackError("per-object self query modifier requires zero threshold and nonzero stat delta")
        scaled = {"quantity": quantity, "power_per": power, "toughness_per": toughness}
        return _envelope(recipients, {"power": 0, "toughness": 0, "keywords": keywords}, quantity=scaled)
    raise PackError(f"unsupported self query characteristic calculation {calculation!r}")


def lower_fixed_query_granted_ability(context, ability, handler):
    """Lower protection-only ``continuous.ability.fixed-query-grant.v1`` or fail closed with fragment diagnostics."""
    _require_handler(handler, _FIXED_QUERY_ABILITY_GRANT, 1, _EVENT, ("handler_id", "schema_version", "event", "condition", "modifier"))
    _require_capabilities(ability, "continuous.ability.fixed_query_grant")
    modifier = handler["modifier"]
    if not isinstance(modifier, dict) or not set(modifier).issubset({"add_abilities", "add_ability_fragments"}):
        raise PackError("fixed-query ability grant carries unsupported modifier fields")
    fragments = modifier.get("add_ability_fragments", [])
    if type(fragments) is not list:
        raise PackError("fixed-query ability grant requires typed ability fragments")
    if not fragments:
        keywords = lower_modifier_keywords(modifier.get("add_abilities", []), schema_version=context.schema_version)
        if not keywords:
            raise PackError("fixed-query ability grant has no keywords or typed ability fragments")
        return _lower_fixed_query_modifier(
            context, ability, handler["condition"], keywords=keywords, allow_token=True,
        )
    fragment_kinds = sorted({fragment.get("kind") for fragment in fragments if isinstance(fragment, dict)})
    if context.schema_version >= 4 and fragment_kinds == ["protection"] and "Protection" in modifier.get("add_abilities", []):
        keywords, protection = _attached_grants(
            {"add_abilities": list(modifier["add_abilities"]), "add_ability_fragments": fragments},
            schema_version=context.schema_version,
        )
        return _lower_fixed_query_modifier(
            context, ability, handler["condition"], keywords=keywords, protection=protection, allow_token=True,
        )
    raise PackError(
        f"fixed-query granted ability fragments {fragment_kinds!r} require V6 granted-ability wire lowering"
    )


def lower_attached_granted_ability(context, ability, handler):
    """Handle ``continuous-attached-fixed-characteristics-granted-ability-v1`` fail-closed."""
    _require_handler(handler, _ATTACHED, 1, _EVENT, ("condition", "event", "handler_id", "modifier", "schema_version"))
    if not _attached_source(context):
        raise PackError("unsupported attached granted-ability source")
    _require_capabilities(ability, "continuous.attached.fixed_characteristics")
    modifier = handler["modifier"]
    if not isinstance(modifier, dict) or not isinstance(modifier.get("add_ability_fragments"), list):
        raise PackError("attached granted-ability descriptor requires typed ability fragments")
    fragments = modifier["add_ability_fragments"]
    fragment_kinds = sorted({fragment.get("kind") for fragment in fragments if isinstance(fragment, dict)})
    if fragments and fragment_kinds != ["protection"]:
        raise PackError(
            f"attached granted ability fragments {fragment_kinds!r} require V6 granted-ability wire lowering"
        )
    return _attachment(context, ability, handler)


def lower_leveler_bands(context, ability):
    """Fail-closed structural validator for ``leveler-bands-v1`` descriptors."""
    _require_static_shell(ability, event=_EVENT)
    handler_ids = [handler.get("handler_id") for handler in ability.handlers if isinstance(handler, dict)]
    if _LEVELER_BANDS not in handler_ids:
        raise PackError("leveler-bands ability is missing its band handler descriptor")
    _require_capabilities(ability, "continuous.characteristics.leveler_bands")
    missing_scope = _COMPONENT_SCOPE not in handler_ids
    raise PackError(
        f"leveler-bands-v1 requires native level-counter band wire lowering "
        f"(handlers={handler_ids!r}, missing_component_scope={missing_scope})"
    )


def lower(context, ability):
    """Return the kind envelope for an admitted characteristic ability."""
    if ability.event != _EVENT:
        return None
    _require_static_shell(ability, event=_EVENT)
    if len(ability.handlers) != 1:
        handler_ids = {handler.get("handler_id") for handler in ability.handlers if isinstance(handler, dict)}
        if _LEVELER_BANDS in handler_ids:
            return lower_leveler_bands(context, ability)
        return _conditional_group(context, ability)
    handler = ability.handlers[0]
    if (not isinstance(handler, dict)
            or handler.get("event") != _EVENT or type(handler.get("schema_version")) is not int):
        raise PackError("unsupported continuous handler envelope")
    identity = handler.get("handler_id"), handler["schema_version"]
    if identity == (_CONDITIONAL, 1) and context.schema_version >= 3:
        return _conditional(context, ability, handler)
    if identity == (_CONDITIONAL_V2, 2) and context.schema_version >= 6:
        return lower_conditional_grant_v2(context, ability, handler)
    if identity == (_CHOSEN_DESIGNATION, 1) and context.schema_version >= 5:
        return _chosen_anthem(context, ability, handler)
    if identity == (_UNLIMITED_HAND_SIZE, 1) and context.schema_version >= 5:
        return _unlimited_hand_size(ability, handler)
    if identity == (_LEVELER_BANDS, 1):
        return lower_leveler_bands(context, ability)
    if not _fields(handler, ("handler_id", "schema_version", "event", "condition", "modifier")):
        raise PackError("unsupported continuous handler envelope")
    if identity == (_ANTHEM, 2):
        return _anthem(context, ability, handler["condition"], handler["modifier"])
    if identity == (_ATTACHED, 1):
        return _attachment(context, ability, handler)
    if identity == (_PAIRED, 1):
        return _paired(context, ability, handler)
    if identity in {(_FIXED_QUERY_GRANT, 1), (_KEYWORD_GRANT_HANDLER, 1)} and context.schema_version >= 5:
        return _fixed_query_grant(context, ability, handler)
    if identity == (_FIXED_QUERY_PROTECTION_GRANT, 2) and context.schema_version >= 4:
        return _fixed_query_grant(context, ability, handler)
    if identity == (_FIXED_QUERY_ABILITY_GRANT, 1):
        return lower_fixed_query_granted_ability(context, ability, handler)
    raise PackError("unsupported continuous handler family or version")


def lower_conditional_grant_v2(context, ability, handler):
    """Fail-closed V6 helper for ``continuous.characteristics.fixed-public-state.v2``.

    Covers public-state conditional ability grants such as Metalcraft
    (e.g. Puresteel Paladin ``static:n2``). Fails closed when the granted
    ability fragments or recipient scope are outside the closed V6 domain.
    """
    if context.schema_version < 6:
        raise PackError("unsupported conditional granted-ability descriptor")
    _require_handler(
        handler, _CONDITIONAL_V2, 2, _EVENT,
        ("handler_id", "schema_version", "event", "source_condition", "target", "modifier"),
    )
    _require_capabilities(ability, _CONDITIONAL_GRANT_CAPABILITY)
    modifier = handler["modifier"]
    if not _fields(modifier, ("add_abilities", "add_ability_fragments", "power", "toughness")):
        raise PackError("conditional granted-ability modifier contains unrepresented fields")
    fragments = modifier["add_ability_fragments"]
    if type(fragments) is not list or not fragments:
        raise PackError("conditional granted-ability modifier requires typed ability fragments")
    if (not _fixed_i32(modifier["power"]) or not _fixed_i32(modifier["toughness"])
            or modifier["power"] != 0 or modifier["toughness"] != 0):
        raise PackError("conditional granted-ability modifier carries unsupported stat deltas")
    condition = lower_public_condition(handler["source_condition"], schema_version=context.schema_version)
    query = _lower_fixed_query_target(context, ability, handler["target"])
    controller = _CONTROLLER[query["target_controller"]] if query["target_controller"] in _CONTROLLER else None
    if controller is None or type(query["exclude_source"]) is not bool:
        raise PackError("unsupported conditional granted-ability recipient controller")
    predicate, extra = lower_conditional_receiver(
        query["predicate"], controller=controller, exclude_source=query["exclude_source"],
        schema_version=context.schema_version,
    )
    if extra is not None:
        raise PackError("conditional granted-ability recipient carries nested guard conditions")
    fragment_kinds = sorted({fragment.get("kind") for fragment in fragments if isinstance(fragment, dict)})
    if fragment_kinds == ["protection"] and "Protection" in modifier["add_abilities"]:
        keywords, protection = _attached_grants(
            {"add_abilities": list(modifier["add_abilities"]), "add_ability_fragments": fragments},
            schema_version=context.schema_version,
        )
        return _lower_fixed_query_modifier(
            context, ability, query, keywords=keywords, protection=protection,
            allow_token=True, extra_condition=condition,
        )
    # Granted activated ability fragments (e.g. Equipment "Equip {0}") are still
    # rejected by Rust validation (`AbilityKind::EquipGrant`); fail closed here
    # rather than dropping the fragment or fake-lowering as plain keywords.
    raise PackError(
        f"conditional granted-ability fragments {fragment_kinds!r} are pending V6 wire lowering "
        f"(condition={condition['kind']}, controller={controller}, subtypes={predicate.get('subtypes_any', ())})"
    )


def lower_attached_quantified_v6(context, ability, handler):
    """Fail-closed V6 helper for ``continuous.attached.fixed-characteristics.v1`` with quantity."""
    if context.schema_version < 6:
        raise PackError("unsupported V6 quantified attachment descriptor")
    _require_handler(handler, _ATTACHED, 1, _EVENT, ("condition", "event", "handler_id", "modifier", "schema_version"))
    if not _attached_source(context):
        raise PackError("unsupported attached characteristic descriptor or attachment form")
    modifier = handler["modifier"]
    if not isinstance(modifier, dict) or modifier.get("quantity") is None:
        raise PackError("V6 quantified attachment requires a declared quantity operand")
    return _lower_attached_like(
        context,
        ability,
        handler,
        expected_relation="source_attached_object",
        required_caps=("continuous.attached.fixed_characteristics",),
        recipient_kind="attached_object",
        allow_quantity=True,
    )


def lower_anthem_v2_v6(context, ability, handler):
    """Fail-closed V6 helper for ``continuous.anthem.fixed-query.v2``."""
    if context.schema_version < 6:
        raise PackError("unsupported V6 fixed-query anthem descriptor")
    _require_handler(handler, _ANTHEM, 2, _EVENT, ("handler_id", "schema_version", "event", "condition", "modifier"))
    return _anthem(context, ability, handler["condition"], handler["modifier"])


def lower_v1(context, ability):
    """Serialize the common descriptor only when the original V1 wire can express it."""
    current = lower(context, ability)
    if current is None:
        return None
    continuous = current["modifier"]
    recipients = continuous["recipients"]
    predicate = recipients["predicate"]
    relation = predicate["controller"]
    exclude_source = predicate["exclude_source"]
    selector = {
        ("context_controller", False): "controlled_creatures",
        ("context_controller", True): "other_controlled_creatures",
        ("any", False): "all_creatures",
    }.get((relation, exclude_source))
    expected = lower_object_predicate(
        _BARE_CREATURE, controller=relation, exclude_source=exclude_source,
    )
    if (recipients["kind"] != "battlefield" or selector is None or predicate != expected
            or continuous["modifier"]["keywords"]):
        raise PackError("continuous descriptor is outside the V1 pack wire")
    return {"kind": "static"}, {"selector": selector, "modifier": continuous["modifier"]}
