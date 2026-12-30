"""Lower source-bound additive continuous modifiers into the shared native predicate."""

from quorune.characteristic_evaluation import type_parts
from quorune.object_predicate import ObjectQuerySpec

from .context import COLORS, PackError
from .predicates import lower_object_predicate
from .quantities import (
    lower_conditional_receiver, lower_modifier_keywords, lower_public_condition, lower_quantified_modifier,
)


_EVENT = "characteristics.evaluate"
_ANTHEM = "continuous.anthem.fixed-query.v2"
_ATTACHED = "continuous.attached.fixed-characteristics.v1"
_PAIRED = "continuous.soulbond.paired-grant.v1"
_CONDITIONAL = "continuous.characteristics.fixed-public-state.v1"
_FIXED_QUERY_GRANT = "continuous.characteristics.fixed-query-grant.v1"
_KEYWORD_GRANT = "continuous.ability.fixed-query-keyword-grant.v1"
_CHOSEN_DESIGNATION = "continuous.characteristics.chosen-designation.v1"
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


def _fixed_i32(value):
    return type(value) is int and -(2**31) <= value < 2**31


def _fields(value, names):
    return isinstance(value, dict) and value.keys() == set(names)


def _source_face_types(context):
    face = context.current_face
    if face is None:
        raise PackError("continuous source requires its verified printed face")
    return type_parts(face.type_line)


def _modifier(power, toughness, keywords, *, protection=()):
    if not _fixed_i32(power) or not _fixed_i32(toughness) or not (power or toughness or keywords or protection):
        raise PackError("continuous modifier requires a fixed nonempty stat or keyword change")
    return {"power": power, "toughness": toughness, "keywords": keywords}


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


def _anthem(context, ability, condition, modifier, *, kind="battlefield"):
    if ("continuous.power_toughness.fixed_anthem" not in ability.capability_dependencies
            or not _fields(modifier, ("power", "toughness"))):
        raise PackError("unsupported fixed-query anthem descriptor")
    receivers, guard = _creature_receivers(context, condition, kind=kind)
    return _envelope(receivers, _modifier(modifier["power"], modifier["toughness"], []), condition=guard)


def _fixed_query_grant(context, ability, handler):
    modifier = handler["modifier"]
    keyword_only = handler["handler_id"] == _KEYWORD_GRANT
    fields = ("add_abilities",) if keyword_only else ("add_abilities", "power", "toughness")
    if ("continuous.ability.fixed_query_keyword_grant" not in ability.capability_dependencies
            or not _fields(modifier, fields)):
        raise PackError("unsupported fixed-query characteristic grant")
    power = modifier.get("power", 0)
    toughness = modifier.get("toughness", 0)
    if (power or toughness) and "continuous.power_toughness.fixed_anthem" not in ability.capability_dependencies:
        raise PackError("fixed-query characteristic grant lacks its stat authority")
    receivers, guard = _creature_receivers(context, handler["condition"], allow_token=True)
    keywords = lower_modifier_keywords(modifier["add_abilities"], schema_version=context.schema_version)
    if not keywords:
        raise PackError("fixed-query characteristic grant has no keywords")
    return _envelope(receivers, _modifier(power, toughness, keywords), condition=guard)


def _chosen_anthem(context, ability, handler):
    if (not _fields(handler, ("handler_id", "schema_version", "event", "designation", "body"))
            or handler["designation"] != "color"
            or "continuous.characteristics.chosen_designation" not in ability.capability_dependencies):
        raise PackError("unsupported chosen designation scope")
    body = handler["body"]
    if (not _fields(body, ("handler_id", "schema_version", "event", "condition", "modifier"))
            or body["handler_id"] != _ANTHEM or body["event"] != _EVENT
            or type(body["schema_version"]) is not int or body["schema_version"] != 2):
        raise PackError("chosen-color effect must retain the complete typed anthem body")
    return _anthem(context, ability, body["condition"], body["modifier"], kind="battlefield_of_chosen_color")


def _unlimited_hand_size(ability, handler):
    if (not _fields(handler, ("handler_id", "schema_version", "event", "spec"))
            or not _fields(handler["spec"], ("schema_version",))
            or type(handler["spec"]["schema_version"]) is not int or handler["spec"]["schema_version"] != 1
            or "hand.cleanup.no_maximum" not in ability.capability_dependencies):
        raise PackError("unlimited hand size requires its exact continuous source")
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
        qualified["protection"] = protection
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
            or not _fields(modifier, (*_ATTACHMENT_DEFAULTS, "add_abilities", "add_ability_fragments", "power", "toughness"))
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


def _attachment(context, ability, handler):
    if (not _attached_source(context) or "continuous.attached.fixed_characteristics" not in ability.capability_dependencies
            or handler["condition"] != {"relation": "source_attached_object", "types_all": ["creature"]}):
        raise PackError("unsupported attached characteristic descriptor or attachment form")
    recipients = {"kind": "attached_object", "predicate": lower_object_predicate(_BARE_CREATURE)}
    modifier = handler["modifier"]
    if context.schema_version >= 3 and isinstance(modifier, dict) and modifier.get("quantity") is not None:
        base, quantity = lower_quantified_modifier(handler, schema_version=context.schema_version)
        return _envelope(recipients, base, quantity=quantity)
    if context.schema_version >= 6 and isinstance(modifier, dict) and (
        modifier.get("type_operations") or modifier.get("remove_all_abilities") is True
    ):
        return _attached_form(context, recipients, modifier)
    if (not _fields(modifier, (*_ATTACHMENT_DEFAULTS, "add_abilities", "add_ability_fragments", "power", "toughness"))
            or any(type(modifier[key]) is not type(value) or modifier[key] != value
                   for key, value in _ATTACHMENT_DEFAULTS.items())):
        raise PackError("unsupported additional attached modifier")
    keywords, protection = _attached_grants(modifier, schema_version=context.schema_version)
    return _envelope(recipients, _modifier(modifier["power"], modifier["toughness"], keywords, protection=protection),
                     protection=protection)


def _paired(context, ability, handler):
    required = {"continuous.soulbond.paired_grant", "pairing.soulbond"}
    modifier = handler["modifier"]
    if (
        context.schema_version < 6
        or not required.issubset(ability.capability_dependencies)
        or handler["condition"] != {"relation": "source_pair", "types_all": ["creature"]}
        or not _fields(modifier, (*_ATTACHMENT_DEFAULTS, "add_abilities", "add_ability_fragments", "power", "toughness"))
        or any(type(modifier[key]) is not type(value) or modifier[key] != value
               for key, value in _ATTACHMENT_DEFAULTS.items())
        or modifier["add_ability_fragments"] != []
    ):
        raise PackError("unsupported paired characteristic grant")
    keywords = lower_modifier_keywords(modifier["add_abilities"], schema_version=context.schema_version)
    recipients = {"kind": "soulbond_pair", "predicate": lower_object_predicate(_BARE_CREATURE)}
    return _envelope(recipients, _modifier(modifier["power"], modifier["toughness"], keywords))


def _conditional(context, ability, handler):
    if (not _fields(handler, {"handler_id", "schema_version", "event", "source_condition", "target", "modifier"})
            or "continuous.characteristics.fixed_public_state" not in ability.capability_dependencies
            or not _fields(handler["modifier"], {"add_abilities", "power", "toughness"})):
        raise PackError("unsupported continuous public condition or modifier")
    target = handler["target"]
    attached = {"exclude_source": False, "kind": "attached", "predicate": None,
                "target_controller": None, "types_all": ["creature"]}
    source = {"exclude_source": False, "kind": "source", "predicate": None,
              "target_controller": None, "types_all": []}
    if target == source:
        types, _, _ = _source_face_types(context)
        if "creature" not in types:
            raise PackError("source-scoped public modifier requires a creature source")
        binding = "source_object"
    elif context.schema_version >= 5 and target == attached:
        if (not _attached_source(context)
                or "continuous.attached.fixed_characteristics" not in ability.capability_dependencies):
            raise PackError("recipient-scoped public modifier needs an admitted attachment source")
        binding = "attached_object"
    else:
        raise PackError("unsupported public-state recipient domain")
    recipients = {"kind": binding, "predicate": lower_object_predicate(_BARE_CREATURE)}
    modifier = handler["modifier"]
    return _envelope(
        recipients, _modifier(
            modifier["power"], modifier["toughness"],
            lower_modifier_keywords(modifier["add_abilities"], schema_version=context.schema_version),
        ),
        condition=lower_public_condition(
            handler["source_condition"], schema_version=context.schema_version,
            attached_recipient=binding == "attached_object",
        ),
    )


def _conditional_group(context, ability):
    """Keep the verified components of one authored continuous ability together."""
    if context.schema_version < 6 or "continuous.characteristics.conditional_recipients" not in ability.capability_dependencies:
        raise PackError("unsupported continuous source scope or recipient group")
    roles = set()
    modifiers = []
    for component in ability.handlers:
        if (not _fields(component, ("handler_id", "schema_version", "event", "source_condition", "target", "modifier", "recipient"))
                or component["handler_id"] != _CONDITIONAL or component["event"] != _EVENT
                or type(component["schema_version"]) is not int or component["schema_version"] != 1):
            raise PackError("conditional group carries an unrepresented continuous component")
        declared = component["recipient"]
        if (not _fields(declared, ("role", "schema_version"))
                or type(declared["schema_version"]) is not int or declared["schema_version"] != 1
                or type(declared["role"]) is not str or declared["role"] in roles):
            raise PackError("conditional group does not identify its distinct recipient roles")
        role = declared["role"]
        roles.add(role)
        if role == "source":
            child = {key: value for key, value in component.items() if key != "recipient"}
            if not _fields(child["target"], ("kind", "target_controller", "exclude_source", "types_all", "predicate")) or child["target"]["kind"] != "source":
                raise PackError("conditional group source role does not bind the source")
            modifiers.append(_conditional(context, ability, child)["modifier"])
            continue
        if role != "other_creatures":
            raise PackError("unsupported conditional modifier recipient role")
        target = component["target"]
        if (not _fields(target, ("kind", "target_controller", "exclude_source", "types_all", "predicate"))
                or target["kind"] != "fixed_query" or target["target_controller"] != "source_controller"
                or target["exclude_source"] is not True or target["types_all"] != []):
            raise PackError("conditional group other-creatures role lost its controller or source exclusion")
        query = {key: target[key] for key in ("target_controller", "predicate", "exclude_source")}
        receivers, extra = _creature_receivers(context, query)
        modifier = component["modifier"]
        if extra is not None or not _fields(modifier, ("add_abilities", "power", "toughness")):
            raise PackError("conditional group carries an additional recipient or stat operand")
        keywords = lower_modifier_keywords(modifier["add_abilities"], schema_version=context.schema_version)
        condition = lower_public_condition(component["source_condition"], schema_version=context.schema_version)
        modifiers.append(_envelope(
            receivers, _modifier(modifier["power"], modifier["toughness"], keywords), condition=condition,
        )["modifier"])
    if roles != {"source", "other_creatures"}:
        raise PackError("conditional group needs every declared source and other-creatures component")
    return {"kind": "qualified_continuous_group", "modifiers": modifiers}


def lower_printed_protection(context, ability):
    """Lower the fixed intrinsic qualities, leaving sibling printed keywords to their owner."""
    if context.schema_version < 4 or ability.event != "continuous":
        return None
    handlers = ability.handlers
    if not any(isinstance(handler, dict) and handler.get("handler_id") == _PRINTED_PROTECTION for handler in handlers):
        return None
    if (ability.active_zone != "battlefield" or ability.effects or ability.destination is not None
            or ability.event_condition is not None or ability.target_schema is not None
            or ability.cost_schema is not None or ability.trigger_limit is not None
            or "protection.typed.debt" not in ability.capability_dependencies):
        raise PackError("unsupported printed protection source scope or additional operands")
    protection = []
    for handler in handlers:
        if (not _fields(handler, ("event", "fragment", "handler_id", "schema_version"))
                or handler["handler_id"] != _PRINTED_PROTECTION or handler["event"] != "continuous"
                or type(handler["schema_version"]) is not int or handler["schema_version"] != 1):
            raise PackError("printed protection carries an additional semantic handler")
        quality = _protection_quality(handler["fragment"])
        if quality in protection:
            raise PackError("printed protection repeats a protection quality")
        protection.append(quality)
    recipients = {
        "kind": "source_object",
        "predicate": lower_object_predicate(ObjectQuerySpec(zones=("battlefield",)).to_dict()),
    }
    return _envelope(recipients, _modifier(0, 0, [], protection=protection), protection=protection)


def lower_printed_qualified_hexproof(context, ability):
    """Read the compiler-bound printed color qualification, without erasing other rules text."""
    if (context.schema_version < 6 or ability.event != "continuous"
            or "target.protection.hexproof_qualified" not in ability.capability_dependencies):
        return None
    if (ability.active_zone != "battlefield" or ability.effects or ability.handlers
            or ability.destination is not None or ability.event_condition is not None
            or ability.target_schema is not None or ability.cost_schema is not None
            or ability.trigger_limit is not None
            or ability.provenance.get("template_id") != "printed-keyword-list-v1"):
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
    recipients = {"kind": "source_object", "predicate": lower_object_predicate(
        ObjectQuerySpec(zones=("battlefield",)).to_dict(),
    )}
    return _envelope(recipients, {"power": 0, "toughness": 0, "keywords": []}, hexproof_from=[colors[clause]])


def lower(context, ability):
    """Return the kind envelope for an admitted characteristic ability."""
    if ability.event != _EVENT:
        return None
    if (ability.active_zone != "battlefield" or ability.effects or ability.destination is not None
            or ability.event_condition is not None or ability.target_schema is not None
            or ability.cost_schema is not None or ability.trigger_limit is not None):
        raise PackError("unsupported continuous source scope or additional semantic operands")
    if len(ability.handlers) != 1:
        return _conditional_group(context, ability)
    handler = ability.handlers[0]
    if (not isinstance(handler, dict)
            or handler.get("event") != _EVENT or type(handler.get("schema_version")) is not int):
        raise PackError("unsupported continuous handler envelope")
    identity = handler.get("handler_id"), handler["schema_version"]
    if identity == (_CONDITIONAL, 1) and context.schema_version >= 3:
        return _conditional(context, ability, handler)
    if identity == (_CHOSEN_DESIGNATION, 1) and context.schema_version >= 5:
        return _chosen_anthem(context, ability, handler)
    if identity == (_UNLIMITED_HAND_SIZE, 1) and context.schema_version >= 5:
        return _unlimited_hand_size(ability, handler)
    if not _fields(handler, ("handler_id", "schema_version", "event", "condition", "modifier")):
        raise PackError("unsupported continuous handler envelope")
    if identity == (_ANTHEM, 2):
        return _anthem(context, ability, handler["condition"], handler["modifier"])
    if identity == (_ATTACHED, 1):
        return _attachment(context, ability, handler)
    if identity == (_PAIRED, 1):
        return _paired(context, ability, handler)
    if identity in {(_FIXED_QUERY_GRANT, 1), (_KEYWORD_GRANT, 1)} and context.schema_version >= 5:
        return _fixed_query_grant(context, ability, handler)
    raise PackError("unsupported continuous handler family or version")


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
