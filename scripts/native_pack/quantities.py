"""Lower the admitted CardProgram amount and stable public quantity forms."""

from dataclasses import replace
import re

from quorune.characteristic_quantity_spec import CharacteristicQuantitySpec
from quorune.object_predicate import ObjectQuerySpec, PermanentStatePredicateSpec
from quorune.semantic_runtime.attached_continuous import AttachedFixedCharacteristicsHandler

from .context import PackError
from .predicates import lower_object_predicate


_BINDING = re.compile(r"[A-Za-z0-9_.:-]{1,192}\Z")
_STAT = frozenset(("power", "toughness"))
_SCALAR = {"binding_id", "characteristic", "coefficient", "history_fact", "kind", "origin", "schema_version"}
_COUNT = {"counter_name", "exclude_attached_object", "exclude_source", "query", "schema_version", "scope"}


def _fields(value, names):
    return isinstance(value, dict) and value.keys() == set(names)


def _i32(value):
    return type(value) is int and -(2**31) <= value < 2**31


def _one(value):
    return type(value) is int and value == 1


def _query(raw):
    try:
        query = ObjectQuerySpec.from_dict(raw)
    except (TypeError, ValueError) as error:
        raise PackError("quantity requires a canonical object query") from error
    if query.to_dict() != raw:
        raise PackError("quantity predicate does not match its source codec")
    return query


def _predicate(query, *, controller=None, exclude_source=None):
    if query.subtypes_all:
        if len(query.subtypes_all) != 1 or query.subtypes_any:
            raise PackError("public quantity supports a singleton required subtype or a subtype union")
        query = replace(query, subtypes_any=query.subtypes_all, subtypes_all=())
    return lower_object_predicate(
        query.to_dict(), zones=["battlefield"], controller=controller, exclude_source=exclude_source,
    )


def lower_public_query(raw):
    if (not _fields(raw, _COUNT) or not _one(raw["schema_version"]) or raw["counter_name"] is not None
            or raw["exclude_attached_object"] is not False or type(raw["exclude_source"]) is not bool):
        raise PackError("unsupported public object-count envelope")
    try:
        typed = CharacteristicQuantitySpec.from_dict(raw)
    except (TypeError, ValueError) as error:
        raise PackError("invalid typed public quantity") from error
    if typed.to_dict() != raw or typed.query is None or typed.query.zones != ("battlefield",):
        raise PackError("public quantity requires exact battlefield input")
    scope = typed.scope.value
    if scope not in ("all_zones", "controller_zone", "attached_to_source"):
        raise PackError("unrepresented public quantity domain")
    if typed.exclude_source and scope == "attached_to_source":
        raise PackError("unrepresented source exclusion in an attached count")
    return {
        "domain": "attached_to_source" if scope == "attached_to_source" else "battlefield",
        "predicate": _predicate(
            typed.query, controller="context_controller" if scope == "controller_zone" else None,
            exclude_source=typed.exclude_source,
        ),
        "reduction": "count",
    }


def amount_binding_id(value):
    """Get the original scoped ID after checking the enclosing amount."""
    if not isinstance(value, dict) or value.get("binding_id") is None:
        return None
    binding = value["binding_id"]
    if type(binding) is not str or _BINDING.fullmatch(binding) is None:
        raise PackError("invalid declared amount binding identity")
    return binding


def _public_amount(value):
    version = value.get("schema_version")
    if type(version) is not int or version not in (1, 2):
        raise PackError("unsupported public query amount version")
    fields = {"coefficient", "kind", "quantity", "schema_version"}
    if version == 2:
        fields.add("binding_id")
    if (not _fields(value, fields) or not _one(value["coefficient"])
            or (version == 2 and amount_binding_id(value) is None)):
        raise PackError("public amount requires its exact coefficient and binding")
    quantity = lower_public_query(value["quantity"])
    attached = quantity["domain"] == "attached_to_source"
    if attached and (version != 1 or quantity["predicate"]["power"] is not None):
        raise PackError("source attachment fallback requires a stable exact count")
    return {"public_query": {"quantity": quantity, "read": "current_or_departure" if attached else "current"}}


def _maximum_amount(raw):
    if (not _fields(raw, {"characteristic", "controller_relation", "query", "reduction", "schema_version"})
            or not _one(raw["schema_version"]) or raw["reduction"] != "maximum"
            or raw["controller_relation"] != "source_controller"
            or type(raw["characteristic"]) is not str or raw["characteristic"] not in _STAT):
        raise PackError("unrepresented public characteristic maximum")
    predicate = _predicate(_query(raw["query"]), controller="context_controller")
    if "creature" not in predicate["types_all"] and predicate["types_any"] != ["creature"]:
        raise PackError("stat maximum requires a creature collection")
    quantity = {"domain": "battlefield", "predicate": predicate, "reduction": {"maximum": raw["characteristic"]}}
    return {"public_query": {"quantity": quantity, "read": "current"}}


def _scalar_amount(value, paid_slot):
    origin = value.get("origin")
    expected = _SCALAR | ({"aggregate"} if origin == "public_characteristic_aggregate" else set())
    if (not _fields(value, expected) or not _one(value["coefficient"])
            or value["history_fact"] is not None or type(value["schema_version"]) is not int):
        raise PackError("unsupported scalar amount fields or multiplier")
    binding = amount_binding_id(value)
    characteristic = value["characteristic"]
    version = value["schema_version"]
    stat = type(characteristic) is str and characteristic in _STAT
    if (origin, version) == ("source_characteristic", 1) and stat and binding is not None:
        return {"source_stat": {"characteristic": characteristic, "read": "current_or_departure"}}
    if (origin, version) == ("paid_sacrifice_creature_stat", 9) and stat and binding is None:
        if type(paid_slot) is not int or not 0 <= paid_slot < 2**16:
            raise PackError("paid-object stat must bind a verified additional-cost slot")
        return {"captured": {"paid_object": {"slot": paid_slot, "characteristic": characteristic}}}
    if (origin, version) == ("committed_cast_spell_mana_value", 8) and characteristic == "mana_value" and binding:
        return {"captured": "committed_cast_mana_value"}
    if (origin, version) == ("public_characteristic_aggregate", 3) and characteristic is None and binding:
        return _maximum_amount(value["aggregate"])
    raise PackError("unsupported scalar amount origin or authority")


def lower_amount(value, *, paid_slot=None):
    """Lower one exact operand; the instruction owner binds its authority and timing."""
    if _i32(value):
        return {"fixed": value}
    if not isinstance(value, dict):
        raise PackError("amount requires a fixed integer or a typed V2 operand")
    kind = value.get("kind")
    if kind == "public_query_effect_amount":
        return _public_amount(value)
    if kind == "scalar_effect_amount":
        return _scalar_amount(value, paid_slot)
    if (kind == "cast_x_effect_amount" and _fields(value, {"coefficient", "kind", "schema_version"})
            and _one(value["coefficient"]) and _one(value["schema_version"])):
        return {"captured": "announced_x"}
    raise PackError("unrepresented effect amount descriptor")


def _static_handler(ability, *, event, zone, capability, handler_id):
    handlers = ability.handlers
    if not any(handler.get("handler_id") == handler_id for handler in handlers):
        return None
    if (ability.event != event or ability.active_zone != zone or len(handlers) != 1
            or ability.effects or ability.target_schema is not None or ability.cost_schema is not None
            or ability.event_condition is not None or ability.destination is not None
            or ability.trigger_limit is not None or capability not in ability.capability_dependencies):
        raise PackError("quantity handler has unrepresented source scope or additional semantics")
    return handlers[0]


def lower_effective_power_definition(ability):
    """Normalize one layer-7a base stat (including signed, stable controlled counts)."""
    handler = _static_handler(
        ability, event="continuous", zone="all", handler_id="ability.static.query-power-toughness-definition.v1",
        capability="continuous.characteristics.query_power_toughness_definition",
    )
    if handler is None:
        return None
    fragment = handler.get("fragment")
    if (not _fields(handler, {"event", "fragment", "handler_id", "schema_version"})
            or handler["event"] != "continuous" or not _one(handler["schema_version"])
            or not _fields(fragment, {"kind", "value"}) or fragment["kind"] != "query_power_toughness_definition"):
        raise PackError("unsupported characteristic definition envelope")
    value = fragment["value"]
    if (not _fields(value, {"define_power", "define_toughness", "quantity", "schema_version"})
            or not _one(value["schema_version"])
            or not all(type(value[key]) is bool for key in ("define_power", "define_toughness"))
            or value["define_power"] == value["define_toughness"]):
        raise PackError("characteristic definition requires exactly one base stat")
    quantity = lower_public_query(value["quantity"])
    if quantity["domain"] != "battlefield" or quantity["predicate"]["power"] is not None:
        raise PackError("characteristic definition requires earlier battlefield facts")
    return {"characteristic": "power" if value["define_power"] else "toughness", "quantity": quantity}


def lower_public_count_reduction(ability):
    """Return the checked self-reduction term to the authoritative price owner."""
    handler = _static_handler(
        ability, event="cast.cost.modify", zone="all", handler_id="modification.cast-cost.self-public.v1",
        capability="casting.cost.self_public_reduction",
    )
    if handler is None:
        return None
    reduction = handler.get("reduction")
    if (not _fields(handler, {"event", "handler_id", "reduction", "schema_version"})
            or handler["event"] != "cast.cost.modify" or not _one(handler["schema_version"])
            or not _fields(reduction, {"schema_version", "terms"}) or not _one(reduction["schema_version"])
            or type(reduction["terms"]) is not list or len(reduction["terms"]) != 1):
        raise PackError("only one declared public count price term is represented")
    term, = reduction["terms"]
    if (not _fields(term, {"metric", "reduction", "schema_version"}) or not _one(term["schema_version"])
            or not _fields(term["reduction"], {"GENERIC"}) or not _one(term["reduction"]["GENERIC"])):
        raise PackError("public price term must reduce one generic mana per object")
    metric = term["metric"]
    if (not _fields(metric, {"color", "kind", "maximum", "minimum", "queries", "require_all", "schema_version", "turn_fact"})
            or metric["kind"] != "object_count" or not _one(metric["schema_version"])
            or any(metric[key] is not None for key in ("color", "maximum", "minimum", "turn_fact"))
            or metric["require_all"] is not False or type(metric["queries"]) is not list or len(metric["queries"]) != 1):
        raise PackError("unsupported public cast price metric")
    quantity = lower_public_query(metric["queries"][0])
    if quantity["domain"] != "battlefield" or quantity["predicate"]["power"] is not None:
        raise PackError("public price needs earlier battlefield facts")
    return {"quantity": quantity, "generic_per": 1}


def lower_quantified_modifier(raw):
    """Lower a verified count-only additive stat modifier from its attached ability."""
    if (not _fields(raw, {"condition", "event", "handler_id", "modifier", "schema_version"})
            or raw["handler_id"] != "continuous.attached.fixed-characteristics.v1"
            or raw["event"] != "characteristics.evaluate" or not _one(raw["schema_version"])):
        raise PackError("unsupported quantified attachment envelope")
    try:
        parsed = AttachedFixedCharacteristicsHandler().validate(raw)
    except (TypeError, ValueError) as error:
        raise PackError("invalid stock attached modifier") from error
    if (parsed.subject_types_all != ("creature",) or parsed.quantity is None
            or parsed.type_operations or parsed.color_operations or parsed.add_abilities or parsed.remove_abilities
            or parsed.remove_all_abilities or parsed.add_rules_text or parsed.add_ability_fragments
            or parsed.power or parsed.toughness or parsed.base_power is not None or parsed.base_toughness is not None
            or parsed.default_creature_stats or parsed.base_stats_from_quantity or parsed.set_name is not None
            or not _i32(parsed.quantity_power) or not _i32(parsed.quantity_toughness)
            or not (parsed.quantity_power or parsed.quantity_toughness)):
        raise PackError("quantified attachment carries unrepresented modifier behavior")
    quantity = lower_public_query(parsed.quantity.to_dict())
    if quantity["predicate"]["power"] is not None:
        raise PackError("attached stat modifier would recurse through completed P/T")
    return {"quantity": quantity, "power_per": parsed.quantity_power, "toughness_per": parsed.quantity_toughness}


def _equipped(subject):
    query = ObjectQuerySpec(zones=("battlefield",), types_all=("artifact",), subtypes_any=("equipment",))
    quantity = {"domain": "attached_to_source", "predicate": _predicate(query), "reduction": "count"}
    return {"kind": "quantity_at_least", "subject": subject, "quantity": quantity, "minimum": 1}


def lower_conditional_receiver(raw, *, controller=None, exclude_source=None):
    query = _query(raw)
    condition = None
    if query.state_predicate is not None:
        if query.state_predicate != PermanentStatePredicateSpec(equipped=True):
            raise PackError("unrepresented stable attachment condition on recipient")
        query = replace(query, state_predicate=None)
        condition = _equipped("recipient")
    predicate = _predicate(query, controller=controller, exclude_source=exclude_source)
    if predicate["power"] is not None:
        raise PackError("live recipient needs earlier-stage facts")
    return predicate, condition


def lower_public_condition(raw):
    if (not _fields(raw, {"amount", "counter_name", "kind", "predicate", "quantity", "schema_version"})
            or type(raw["schema_version"]) is not int or raw["schema_version"] != 2
            or raw["counter_name"] is not None):
        raise PackError("unrepresented public condition envelope")
    if raw["kind"] == "query_count_at_least" and raw["predicate"] is None:
        quantity = lower_public_query(raw["quantity"])
        if not _i32(raw["amount"]) or raw["amount"] < 0 or quantity["predicate"]["power"] is not None:
            raise PackError("public count threshold needs stable, bounded facts")
        return {"kind": "quantity_at_least", "subject": "source", "quantity": quantity, "minimum": raw["amount"]}
    if raw["kind"] == "source_matches_query" and raw["amount"] is None and raw["quantity"] is None:
        query = _query(raw["predicate"])
        if query == ObjectQuerySpec(zones=("battlefield",), state_predicate=PermanentStatePredicateSpec(equipped=True)):
            return _equipped("source")
        predicate = _predicate(query)
        if predicate["power"] is not None:
            raise PackError("stable condition cannot read completed power")
        return {"kind": "object_matches", "subject": "source", "predicate": predicate}
    raise PackError("unsupported public condition")
