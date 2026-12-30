"""Lower source-bound additive continuous modifiers into the shared native predicate."""

from quorune.characteristic_evaluation import type_parts
from quorune.object_predicate import ObjectQuerySpec

from .context import KEYWORDS, PackError
from .predicates import lower_object_predicate
from .quantities import lower_conditional_receiver, lower_public_condition, lower_quantified_modifier


_EVENT = "characteristics.evaluate"
_ANTHEM = "continuous.anthem.fixed-query.v2"
_ATTACHED = "continuous.attached.fixed-characteristics.v1"
_CONDITIONAL = "continuous.characteristics.fixed-public-state.v1"
_BARE_CREATURE = ObjectQuerySpec(zones=("battlefield",), types_all=("creature",)).to_dict()
_CONTROLLER = {
    "any": "any",
    "source_controller": "context_controller",
    "source_opponents": "opponent",
}
_ATTACHMENT_DEFAULTS = {
    "add_ability_fragments": [],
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


def _modifier(power, toughness, keywords):
    if not _fixed_i32(power) or not _fixed_i32(toughness) or not (power or toughness or keywords):
        raise PackError("continuous modifier requires a fixed nonempty stat or keyword change")
    return {"power": power, "toughness": toughness, "keywords": keywords}


def _anthem(context, ability, condition, modifier):
    if ("continuous.power_toughness.fixed_anthem" not in ability.capability_dependencies
            or not _fields(condition, ("target_controller", "predicate", "exclude_source"))
            or type(condition["target_controller"]) is not str
            or condition["target_controller"] not in _CONTROLLER
            or type(condition["exclude_source"]) is not bool
            or not _fields(modifier, ("power", "toughness"))):
        raise PackError("unsupported fixed-query anthem descriptor")
    controller = _CONTROLLER[condition["target_controller"]]
    if context.schema_version >= 3:
        predicate, guard = lower_conditional_receiver(
            condition["predicate"], controller=controller, exclude_source=condition["exclude_source"],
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
        raise PackError("anthem needs a creature predicate available before stat modifiers")
    return _envelope(
        {"kind": "battlefield", "predicate": predicate},
        _modifier(modifier["power"], modifier["toughness"], []), condition=guard,
    )


def _envelope(recipients, modifier, *, condition=None, quantity=None):
    base = {"recipients": recipients, "modifier": modifier}
    if condition is None and quantity is None:
        return {"kind": "continuous", "modifier": base}
    qualified = {"base": base}
    if condition is not None:
        qualified["condition"] = condition
    if quantity is not None:
        qualified["quantity"] = quantity
    return {"kind": "qualified_continuous", "modifier": qualified}


def _keywords(values):
    if not isinstance(values, list):
        raise PackError("continuous grant requires its typed keyword list")
    result = []
    for value in values:
        keyword = KEYWORDS.get(value.casefold()) if type(value) is str else None
        if keyword is None or keyword in result:
            raise PackError("unsupported or repeated continuous keyword")
        result.append(keyword)
    return result


def _attachment(context, ability, handler):
    card_types, subtypes, _ = type_parts(context.record.type_line)
    equipment = "artifact" in card_types and "equipment" in subtypes
    aura = context.schema_version >= 3 and "enchantment" in card_types and "aura" in subtypes
    if (not (equipment or aura) or "continuous.attached.fixed_characteristics" not in ability.capability_dependencies
            or handler["condition"] != {"relation": "source_attached_object", "types_all": ["creature"]}):
        raise PackError("unsupported attached characteristic descriptor or attachment form")
    recipients = {"kind": "attached_object", "predicate": lower_object_predicate(_BARE_CREATURE)}
    modifier = handler["modifier"]
    if context.schema_version >= 3 and isinstance(modifier, dict) and modifier.get("quantity") is not None:
        return _envelope(
            recipients, {"power": 0, "toughness": 0, "keywords": []},
            quantity=lower_quantified_modifier(handler),
        )
    if (not _fields(modifier, (*_ATTACHMENT_DEFAULTS, "add_abilities", "power", "toughness"))
            or any(type(modifier[key]) is not type(value) or modifier[key] != value
                   for key, value in _ATTACHMENT_DEFAULTS.items())):
        raise PackError("unsupported additional attached modifier")
    return _envelope(
        recipients, _modifier(modifier["power"], modifier["toughness"], _keywords(modifier["add_abilities"])),
    )


def _conditional(context, ability, handler):
    if (not _fields(handler, {"handler_id", "schema_version", "event", "source_condition", "target", "modifier"})
            or "continuous.characteristics.fixed_public_state" not in ability.capability_dependencies
            or not _fields(handler["modifier"], {"add_abilities", "power", "toughness"})):
        raise PackError("unsupported continuous public condition or modifier")
    target = handler["target"]
    if target != {"exclude_source": False, "kind": "source", "predicate": None, "target_controller": None, "types_all": []}:
        raise PackError("unsupported public-state recipient domain")
    types, _, _ = type_parts(context.record.type_line)
    if "creature" not in types:
        raise PackError("source-scoped public modifier requires a creature source")
    recipients = {"kind": "source_object", "predicate": lower_object_predicate(_BARE_CREATURE)}
    modifier = handler["modifier"]
    return _envelope(
        recipients, _modifier(modifier["power"], modifier["toughness"], _keywords(modifier["add_abilities"])),
        condition=lower_public_condition(handler["source_condition"]),
    )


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
    if not _fields(handler, ("handler_id", "schema_version", "event", "condition", "modifier")):
        raise PackError("unsupported continuous handler envelope")
    if identity == (_ANTHEM, 2):
        return _anthem(context, ability, handler["condition"], handler["modifier"])
    if identity == (_ATTACHED, 1):
        return _attachment(context, ability, handler)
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
