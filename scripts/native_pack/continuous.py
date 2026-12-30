"""Lower source-bound additive continuous modifiers into the shared native predicate."""

from quorune.characteristic_evaluation import type_parts
from quorune.object_predicate import ObjectQuerySpec

from .context import KEYWORDS, PackError
from .predicates import lower_object_predicate


_EVENT = "characteristics.evaluate"
_ANTHEM = "continuous.anthem.fixed-query.v2"
_ATTACHED = "continuous.attached.fixed-characteristics.v1"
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


def _anthem(ability, condition, modifier):
    if ("continuous.power_toughness.fixed_anthem" not in ability.capability_dependencies
            or not _fields(condition, ("target_controller", "predicate", "exclude_source"))
            or type(condition["target_controller"]) is not str
            or condition["target_controller"] not in _CONTROLLER
            or type(condition["exclude_source"]) is not bool
            or not _fields(modifier, ("power", "toughness"))):
        raise PackError("unsupported fixed-query anthem descriptor")
    predicate = lower_object_predicate(
        condition["predicate"],
        zones=["battlefield"],
        controller=_CONTROLLER[condition["target_controller"]],
        exclude_source=condition["exclude_source"],
    )
    if (predicate.get("power") is not None
            or ("creature" not in predicate.get("types_all", ())
                and predicate.get("types_any") != ["creature"])):
        raise PackError("anthem needs a creature predicate available before stat modifiers")
    return {"kind": "battlefield", "predicate": predicate}, _modifier(
        modifier["power"], modifier["toughness"], [],
    )


def _equipment(context, ability, condition, modifier):
    card_types, subtypes, _ = type_parts(context.record.type_line)
    if ("artifact" not in card_types or "equipment" not in subtypes
            or "continuous.attached.fixed_characteristics" not in ability.capability_dependencies
            or condition != {"relation": "source_attached_object", "types_all": ["creature"]}
            or not _fields(modifier, (*_ATTACHMENT_DEFAULTS, "add_abilities", "power", "toughness"))
            or any(type(modifier[key]) is not type(value) or modifier[key] != value
                   for key, value in _ATTACHMENT_DEFAULTS.items())
            or not isinstance(modifier["add_abilities"], list)):
        raise PackError("unsupported attached characteristic descriptor or attachment form")
    keywords = []
    for value in modifier["add_abilities"]:
        keyword = KEYWORDS.get(value.casefold()) if type(value) is str else None
        if keyword is None or keyword in keywords:
            raise PackError("unsupported or repeated attached keyword")
        keywords.append(keyword)
    predicate = lower_object_predicate(_BARE_CREATURE, zones=["battlefield"])
    return {"kind": "attached_object", "predicate": predicate}, _modifier(
        modifier["power"], modifier["toughness"], keywords,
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
    if (not _fields(handler, ("handler_id", "schema_version", "event", "condition", "modifier"))
            or handler["event"] != _EVENT or type(handler["schema_version"]) is not int):
        raise PackError("unsupported continuous handler envelope")
    if (handler["handler_id"], handler["schema_version"]) == (_ANTHEM, 2):
        recipients, modifier = _anthem(ability, handler["condition"], handler["modifier"])
    elif (handler["handler_id"], handler["schema_version"]) == (_ATTACHED, 1):
        recipients, modifier = _equipment(context, ability, handler["condition"], handler["modifier"])
    else:
        raise PackError("unsupported continuous handler family or version")
    return {"kind": "continuous", "modifier": {"recipients": recipients, "modifier": modifier}}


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
