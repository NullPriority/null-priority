"""Lower the admitted CardProgram amount and stable public quantity forms."""

from dataclasses import replace
import re

from quorune.characteristic_quantity_spec import CharacteristicQuantitySpec
from quorune.object_predicate import ObjectQuerySpec, PermanentStatePredicateSpec
from quorune.self_cast_reductions import CastReductionObjectQuery, CastReductionQueryScope
from quorune.semantic_runtime.attached_continuous import AttachedFixedCharacteristicsHandler

from .context import COLORS, KEYWORDS, PackError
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


def _predicate(query, *, controller=None, exclude_source=None, schema_version=3, allow_token=False):
    if query.subtypes_all:
        if len(query.subtypes_all) != 1 or query.subtypes_any:
            raise PackError("public quantity supports a singleton required subtype or a subtype union")
        query = replace(query, subtypes_any=query.subtypes_all, subtypes_all=())
    return lower_object_predicate(
        query.to_dict(), zones=["battlefield"], controller=controller, exclude_source=exclude_source,
        schema_version=schema_version, allow_token=allow_token,
    )


def lower_public_query(raw, *, schema_version=3):
    if isinstance(raw, dict) and raw.get("reduction") == "devotion":
        return _lower_devotion(raw, schema_version)
    if (not _fields(raw, _COUNT) or not _one(raw["schema_version"]) or raw["counter_name"] is not None
            or raw["exclude_attached_object"] is not False or type(raw["exclude_source"]) is not bool):
        raise PackError("unsupported public object-count envelope")
    try:
        typed = CharacteristicQuantitySpec.from_dict(raw)
    except (TypeError, ValueError) as error:
        raise PackError("invalid typed public quantity") from error
    if typed.to_dict() != raw or typed.query is None:
        raise PackError("quantity requires exact typed input")
    scope = typed.scope.value
    if typed.query.zones == ("hand",):
        if (schema_version < 4 or scope != "controller_zone" or typed.exclude_source
                or typed.query != ObjectQuerySpec(zones=("hand",))):
            raise PackError("private hand quantity requires an unfiltered controller hand count")
        return {
            "domain": "controller_hand_count",
            "predicate": lower_object_predicate(typed.query.to_dict(), zones=["hand"]),
            "reduction": "count",
        }
    if typed.query.zones != ("battlefield",):
        raise PackError("public quantity requires exact battlefield input")
    if scope not in ("all_zones", "controller_zone", "attached_to_source"):
        raise PackError("unrepresented public quantity domain")
    if typed.exclude_source and scope == "attached_to_source":
        raise PackError("unrepresented source exclusion in an attached count")
    return {
        "domain": "attached_to_source" if scope == "attached_to_source" else "battlefield",
        "predicate": _predicate(
            typed.query, controller="context_controller" if scope == "controller_zone" else None,
            exclude_source=typed.exclude_source, schema_version=schema_version,
        ),
        "reduction": "count",
    }


def _lower_devotion(raw, schema_version):
    if (schema_version < 6 or not _fields(raw, _COUNT | {"reduction", "mana_colors", "multiplier", "offset"})
            or type(raw["schema_version"]) is not int or raw["schema_version"] != 2
            or raw["scope"] != "controller_zone" or raw["counter_name"] is not None
            or raw["exclude_source"] is not False or raw["exclude_attached_object"] is not False
            or not _one(raw["multiplier"]) or type(raw["offset"]) is not int or raw["offset"] != 0
            or type(raw["mana_colors"]) is not list or len(raw["mana_colors"]) != 1
            or type(raw["mana_colors"][0]) is not str or raw["mana_colors"][0] not in ("W", "U", "B", "R", "G")):
        raise PackError("devotion needs its exact single-color controller quantity")
    query = _query(raw["query"])
    if query != ObjectQuerySpec(zones=("battlefield",)):
        raise PackError("devotion considers all permanents controlled by the effect's actor")
    return {
        "domain": {"controller_devotion": COLORS[raw["mana_colors"][0]]},
        "predicate": _predicate(query, schema_version=schema_version),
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


def _public_amount(value, schema_version):
    version = value.get("schema_version")
    if type(version) is not int or version not in (1, 2):
        raise PackError("unsupported public query amount version")
    fields = {"coefficient", "kind", "quantity", "schema_version"}
    if version == 2:
        fields.add("binding_id")
    if (not _fields(value, fields) or not _one(value["coefficient"])
            or (version == 2 and amount_binding_id(value) is None)):
        raise PackError("public amount requires its exact coefficient and binding")
    quantity = lower_public_query(value["quantity"], schema_version=schema_version)
    attached = quantity["domain"] == "attached_to_source"
    if attached and (version != 1 or quantity["predicate"]["power"] is not None):
        raise PackError("source attachment fallback requires a stable exact count")
    return {"public_query": {"quantity": quantity, "read": "current_or_departure" if attached else "current"}}


def _stat_reduction(raw, reduction, *, schema_version=3):
    if (not _fields(raw, {"characteristic", "controller_relation", "query", "reduction", "schema_version"})
            or not _one(raw["schema_version"]) or raw["reduction"] != reduction
            or raw["controller_relation"] != "source_controller"
            or type(raw["characteristic"]) is not str or raw["characteristic"] not in _STAT):
        raise PackError("unrepresented public characteristic reduction")
    predicate = _predicate(_query(raw["query"]), controller="context_controller", schema_version=schema_version)
    if "creature" not in predicate["types_all"] and predicate["types_any"] != ["creature"]:
        raise PackError("stat reduction requires a creature collection")
    return {"domain": "battlefield", "predicate": predicate, "reduction": {reduction: raw["characteristic"]}}


def _scalar_amount(value, paid_slot, schema_version):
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
        return {"public_query": {
            "quantity": _stat_reduction(value["aggregate"], "maximum", schema_version=schema_version),
            "read": "current",
        }}
    raise PackError("unsupported scalar amount origin or authority")


def _paid_addon_amount(value, paid_addon, schema_version):
    if (schema_version < 6 or not _fields(value, _SCALAR | {"multikicker"})
            or type(value["schema_version"]) is not int or value["schema_version"] != 5
            or not _one(value["coefficient"])
            or any(value[key] is not None for key in ("characteristic", "binding_id", "history_fact"))
            or not isinstance(paid_addon, tuple) or len(paid_addon) != 2):
        raise PackError("multi-paid amount requires its exact authorized cast add-on")
    slot, declared = paid_addon
    if (type(slot) is not int or not 0 <= slot < 65535
            or not _fields(declared, ("instance_id", "requirements", "schema_version"))
            or value["multikicker"] != declared):
        raise PackError("multi-paid amount must bind its same authored casting term")
    return {"captured": {"paid_addon_count": {"slot": slot}}}


def lower_paired_stat_aggregate(power, toughness, *, schema_version=3):
    """Lower paired +X/+X public maximum aggregates sharing one exact binding."""
    if not isinstance(power, dict) or not isinstance(toughness, dict):
        raise PackError("paired stat aggregate requires two typed scalar operands")
    if (power.get("kind") != "scalar_effect_amount" or toughness.get("kind") != "scalar_effect_amount"
            or power.get("origin") != "public_characteristic_aggregate"
            or toughness.get("origin") != "public_characteristic_aggregate"):
        raise PackError("paired stat aggregate requires public characteristic aggregate operands")
    power_binding = amount_binding_id(power)
    toughness_binding = amount_binding_id(toughness)
    if power_binding is None or toughness_binding is None or power_binding != toughness_binding:
        raise PackError("paired stat aggregate operands must share one non-empty binding_id")
    if power.get("aggregate") != toughness.get("aggregate"):
        raise PackError("paired stat aggregate operands must snapshot the same aggregate")
    lowered = _scalar_amount(power, None, schema_version)
    lowered_toughness = _scalar_amount(toughness, None, schema_version)
    if lowered != lowered_toughness:
        raise PackError("paired stat aggregate operands lowered to different quantities")
    return {"amount": lowered, "binding_id": power_binding}


def lower_amount(value, *, paid_slot=None, paid_addon=None, schema_version=3):
    """Lower one exact operand; the instruction owner binds its authority and timing."""
    if _i32(value):
        return {"fixed": value}
    if not isinstance(value, dict):
        raise PackError("amount requires a fixed integer or a typed V2 operand")
    kind = value.get("kind")
    if kind == "public_query_effect_amount":
        return _public_amount(value, schema_version)
    if kind == "scalar_effect_amount":
        if value.get("origin") == "multikicker_count":
            return _paid_addon_amount(value, paid_addon, schema_version)
        return _scalar_amount(value, paid_slot, schema_version)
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


def lower_public_count_reduction(ability, *, schema_version=3):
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
    fields = {"color", "kind", "maximum", "minimum", "queries", "require_all", "schema_version", "turn_fact"}
    if (not isinstance(metric, dict)
            or any(metric.get(key) is not None for key in ("color", "maximum", "minimum", "turn_fact"))
            or metric.get("require_all") is not False):
        raise PackError("unsupported public cast price metric")
    if (_fields(metric, fields) and metric["kind"] == "object_count" and _one(metric["schema_version"])
            and type(metric["queries"]) is list and len(metric["queries"]) == 1):
        raw = metric["queries"][0]
        try:
            count = CastReductionObjectQuery.from_dict(raw)
        except (TypeError, ValueError) as error:
            raise PackError("public count price requires its exact cast query") from error
        if (count.to_dict() != raw or count.query.zones != ("battlefield",)
                or count.scope not in (CastReductionQueryScope.ALL_ZONES, CastReductionQueryScope.CONTROLLER_ZONE)):
            raise PackError("public count price needs an exact supported battlefield scope")
        controller = "context_controller" if count.scope == CastReductionQueryScope.CONTROLLER_ZONE else None
        predicate = _predicate(count.query, controller=controller, schema_version=schema_version)
        if predicate["power"] is not None:
            raise PackError("public count price needs earlier battlefield facts")
        quantity = {"domain": "battlefield", "predicate": predicate, "reduction": "count"}
    elif (schema_version >= 4 and _fields(metric, fields | {"aggregate", "counter_name"})
            and metric["kind"] == "public_characteristic_aggregate"
            and type(metric["schema_version"]) is int and metric["schema_version"] == 3
            and metric["counter_name"] is None and metric["queries"] == []
            and "quantity_expression.public_characteristic_aggregate" in ability.capability_dependencies):
        quantity = _stat_reduction(metric["aggregate"], "sum", schema_version=schema_version)
    else:
        raise PackError("unsupported public cast price metric")
    return {"quantity": quantity, "generic_per": 1}


def lower_modifier_keywords(values, *, schema_version=3):
    if not isinstance(values, list):
        raise PackError("continuous grant requires its typed keyword list")
    keywords = []
    for value in values:
        keyword = KEYWORDS.get(value.casefold()) if type(value) is str else None
        if keyword is None or keyword in keywords or (keyword == "shroud" and schema_version < 4):
            raise PackError("unsupported or repeated continuous keyword")
        keywords.append(keyword)
    return keywords


def lower_quantified_modifier(raw, *, schema_version=3):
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
            or parsed.type_operations or parsed.color_operations or parsed.remove_abilities
            or (schema_version < 4 and parsed.add_abilities)
            or parsed.remove_all_abilities or parsed.add_rules_text or parsed.add_ability_fragments
            or parsed.power or parsed.toughness or parsed.base_power is not None or parsed.base_toughness is not None
            or parsed.default_creature_stats or parsed.base_stats_from_quantity or parsed.set_name is not None
            or not _i32(parsed.quantity_power) or not _i32(parsed.quantity_toughness)
            or not (parsed.quantity_power or parsed.quantity_toughness)):
        raise PackError("quantified attachment carries unrepresented modifier behavior")
    quantity = lower_public_query(parsed.quantity.to_dict(), schema_version=schema_version)
    if quantity["predicate"]["power"] is not None:
        raise PackError("attached stat modifier would recurse through completed P/T")
    base = {
        "power": 0,
        "toughness": 0,
        "keywords": lower_modifier_keywords(list(parsed.add_abilities), schema_version=schema_version),
    }
    scaled = {"quantity": quantity, "power_per": parsed.quantity_power, "toughness_per": parsed.quantity_toughness}
    return base, scaled


def _equipped(subject):
    query = ObjectQuerySpec(zones=("battlefield",), types_all=("artifact",), subtypes_any=("equipment",))
    quantity = {"domain": "attached_to_source", "predicate": _predicate(query), "reduction": "count"}
    return {"kind": "quantity_at_least", "subject": subject, "quantity": quantity, "minimum": 1}


def lower_conditional_receiver(raw, *, controller=None, exclude_source=None, schema_version=3, allow_token=False):
    query = _query(raw)
    condition = None
    if query.state_predicate is not None:
        if query.state_predicate != PermanentStatePredicateSpec(equipped=True):
            raise PackError("unrepresented stable attachment condition on recipient")
        query = replace(query, state_predicate=None)
        condition = _equipped("recipient")
    predicate = _predicate(
        query, controller=controller, exclude_source=exclude_source,
        schema_version=schema_version, allow_token=allow_token,
    )
    if predicate["power"] is not None:
        raise PackError("live recipient needs earlier-stage facts")
    return predicate, condition


def lower_public_condition(raw, *, schema_version=3, attached_recipient=False):
    if (schema_version >= 4 and _fields(raw, {"amount", "counter_name", "kind", "schema_version"})
            and raw["kind"] == "source_counter_at_least" and _one(raw["schema_version"])
            and type(raw["amount"]) is int and 0 < raw["amount"] < 2**32):
        counter = raw["counter_name"]
        if counter == "+1/+1":
            return {"kind": "source_counter_at_least", "counter": "plus_one_plus_one", "minimum": raw["amount"]}
        if schema_version >= 5 and counter == "page":
            return {"kind": "source_counter_at_least", "counter": "page", "minimum": raw["amount"]}
        raise PackError("unrepresented public source counter")
    commander = {"amount": 1, "counter_name": None, "fact": "controller_controls_own_commander",
                 "fact_parameter": None, "kind": "public_fact_at_least", "predicate": None,
                 "quantity": None, "schema_version": 4}
    if schema_version >= 4 and raw == commander and _one(raw["amount"]) and type(raw["schema_version"]) is int:
        return {"kind": "controller_controls_own_commander"}
    if (not _fields(raw, {"amount", "counter_name", "kind", "predicate", "quantity", "schema_version"})
            or type(raw["schema_version"]) is not int or raw["schema_version"] != 2
            or raw["counter_name"] is not None):
        raise PackError("unrepresented public condition envelope")
    if raw["kind"] == "query_count_at_least" and raw["predicate"] is None:
        quantity = lower_public_query(raw["quantity"], schema_version=schema_version)
        if not _i32(raw["amount"]) or raw["amount"] < 0 or quantity["predicate"]["power"] is not None:
            raise PackError("public count threshold needs stable, bounded facts")
        return {"kind": "quantity_at_least", "subject": "source", "quantity": quantity, "minimum": raw["amount"]}
    if (schema_version >= 5 and attached_recipient and raw["kind"] == "attached_matches_query"
            and raw["amount"] is None and raw["quantity"] is None):
        predicate = _predicate(_query(raw["predicate"]), schema_version=schema_version)
        if predicate.get("power") is not None or predicate.get("keywords_all"):
            raise PackError("attached condition requires earlier characteristic facts")
        return {"kind": "object_matches", "subject": "recipient", "predicate": predicate}
    if raw["kind"] == "source_matches_query" and raw["amount"] is None and raw["quantity"] is None:
        query = _query(raw["predicate"])
        if query == ObjectQuerySpec(zones=("battlefield",), state_predicate=PermanentStatePredicateSpec(equipped=True)):
            return _equipped("source")
        predicate = _predicate(query, schema_version=schema_version)
        if predicate["power"] is not None:
            raise PackError("stable condition cannot read completed power")
        return {"kind": "object_matches", "subject": "source", "predicate": predicate}
    raise PackError("unsupported public condition")


def lower_activation_condition(raw, *, schema_version=3):
    """Lower the two represented stock public activation conditions."""
    if (schema_version < 5 or not _fields(raw, ("card_type", "kind", "minimum"))
            or raw["card_type"] is not None or raw["minimum"] is not None):
        raise PackError("unsupported stock public activation condition envelope")
    if raw["kind"] == "token_created_this_turn":
        return {"kind": "controller_created_token_this_turn"}
    if raw["kind"] == "controls_three_same_named_lands":
        lands = ObjectQuerySpec(zones=("battlefield",), types_all=("land",))
        quantity = {
            "domain": "battlefield",
            "predicate": _predicate(lands, controller="context_controller", schema_version=schema_version),
            "reduction": "maximum_name_count",
        }
        return {"kind": "quantity_at_least", "subject": "source", "quantity": quantity, "minimum": 3}
    raise PackError("unsupported stock public activation condition kind")
