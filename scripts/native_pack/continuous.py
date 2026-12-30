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
_CONDITIONAL = "continuous.characteristics.fixed-public-state.v1"
_FIXED_QUERY_GRANT = "continuous.characteristics.fixed-query-grant.v1"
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
    if ("continuous.ability.fixed_query_keyword_grant" not in ability.capability_dependencies
            or not _fields(modifier, ("add_abilities", "power", "toughness"))
            or ((modifier["power"] or modifier["toughness"])
                and "continuous.power_toughness.fixed_anthem" not in ability.capability_dependencies)):
        raise PackError("unsupported fixed-query characteristic grant")
    receivers, guard = _creature_receivers(context, handler["condition"], allow_token=True)
    keywords = lower_modifier_keywords(modifier["add_abilities"], schema_version=context.schema_version)
    return _envelope(receivers, _modifier(modifier["power"], modifier["toughness"], keywords), condition=guard)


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


def _envelope(recipients, modifier, *, condition=None, quantity=None, protection=()):
    base = {"recipients": recipients, "modifier": modifier}
    if condition is None and quantity is None and not protection:
        return {"kind": "continuous", "modifier": base}
    qualified = {"base": base}
    if condition is not None:
        qualified["condition"] = condition
    if quantity is not None:
        qualified["quantity"] = quantity
    if protection:
        qualified["protection"] = protection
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


def _attachment(context, ability, handler):
    card_types, subtypes, _ = _source_face_types(context)
    equipment = "artifact" in card_types and "equipment" in subtypes
    aura = context.schema_version >= 3 and "enchantment" in card_types and "aura" in subtypes
    if (not (equipment or aura) or "continuous.attached.fixed_characteristics" not in ability.capability_dependencies
            or handler["condition"] != {"relation": "source_attached_object", "types_all": ["creature"]}):
        raise PackError("unsupported attached characteristic descriptor or attachment form")
    recipients = {"kind": "attached_object", "predicate": lower_object_predicate(_BARE_CREATURE)}
    modifier = handler["modifier"]
    if context.schema_version >= 3 and isinstance(modifier, dict) and modifier.get("quantity") is not None:
        base, quantity = lower_quantified_modifier(handler, schema_version=context.schema_version)
        return _envelope(recipients, base, quantity=quantity)
    if (not _fields(modifier, (*_ATTACHMENT_DEFAULTS, "add_abilities", "add_ability_fragments", "power", "toughness"))
            or any(type(modifier[key]) is not type(value) or modifier[key] != value
                   for key, value in _ATTACHMENT_DEFAULTS.items())):
        raise PackError("unsupported additional attached modifier")
    keywords, protection = _attached_grants(modifier, schema_version=context.schema_version)
    return _envelope(recipients, _modifier(modifier["power"], modifier["toughness"], keywords, protection=protection),
                     protection=protection)


def _conditional(context, ability, handler):
    if (not _fields(handler, {"handler_id", "schema_version", "event", "source_condition", "target", "modifier"})
            or "continuous.characteristics.fixed_public_state" not in ability.capability_dependencies
            or not _fields(handler["modifier"], {"add_abilities", "power", "toughness"})):
        raise PackError("unsupported continuous public condition or modifier")
    target = handler["target"]
    if target != {"exclude_source": False, "kind": "source", "predicate": None, "target_controller": None, "types_all": []}:
        raise PackError("unsupported public-state recipient domain")
    types, _, _ = _source_face_types(context)
    if "creature" not in types:
        raise PackError("source-scoped public modifier requires a creature source")
    recipients = {"kind": "source_object", "predicate": lower_object_predicate(_BARE_CREATURE)}
    modifier = handler["modifier"]
    return _envelope(
        recipients, _modifier(
            modifier["power"], modifier["toughness"],
            lower_modifier_keywords(modifier["add_abilities"], schema_version=context.schema_version),
        ),
        condition=lower_public_condition(handler["source_condition"], schema_version=context.schema_version),
    )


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


def lower(context, ability):
    """Return the kind envelope for an admitted characteristic ability."""
    if ability.event != _EVENT:
        return None
    if (ability.active_zone != "battlefield" or ability.effects or ability.destination is not None
            or ability.event_condition is not None or ability.target_schema is not None
            or ability.cost_schema is not None or ability.trigger_limit is not None
            or len(ability.handlers) != 1):
        raise PackError("unsupported continuous source scope or additional semantic operands")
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
    if identity == (_FIXED_QUERY_GRANT, 1) and context.schema_version >= 5:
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
