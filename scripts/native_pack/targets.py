"""Lower the closed target domains shared by the native action and result owners."""

from quorune.compiler.direct_target import permanent_target_schema
from quorune.object_predicate import ObjectQuerySpec
from .context import CARD_TYPES, PackError
from .predicates import lower_object_predicate

ANY_TARGET = {"zones": ["player", "battlefield"], "categories": ["player", "permanent"],
              "predicate": "damageable", "count": 1}
PERMANENT_OR_PLAYER = {"zones": ["player", "battlefield"], "categories": ["player", "permanent"], "count": 1}
ONE_PLAYER = {"zones": ["player"], "categories": ["player"], "count": 1}
ONE_CREATURE = permanent_target_schema(types_any=("creature",))
ONE_STACK_SPELL = {"zones": ["stack"], "categories": ["spell"], "source_exclusion": True, "count": 1}
EQUIP_CREATURE = {"categories": ["permanent"], "controller": "you", "count": 1,
                  "creature": True, "zones": ["battlefield"]}
ONE_DEFENDER = {"categories": ["permanent"], "count": 1, "keywords_all": ["defender"],
                "types_all": ["creature"], "zones": ["battlefield"]}

_REQUIRED_FIELDS = frozenset(("categories", "zones"))
_BASE_OPTIONAL_FIELDS = frozenset((
    "types_any", "types_none", "controller", "controller_relation", "owner_relation", "mana_value_max",
))
_V6_CHARACTERISTIC_FIELDS = frozenset(("subtypes_any", "supertypes_any", "source_exclusion"))
_CONTROLLER_MAP = {"any": "any", "you": "context_controller", "opponent": "opponent"}
_OBJECT_ZONE_CATEGORIES = ((["battlefield"], ["permanent"]), (["graveyard"], ["card"]), (["exile"], ["card"]))


def is_creature_target_list(targets):
    """Return True when targets binds one battlefield creature slot."""
    if targets == ["creature"]:
        return True
    if len(targets) == 1 and isinstance(targets[0], dict):
        predicate = (targets[0].get("object") or {}).get("predicate")
        if isinstance(predicate, dict) and predicate.get("zones") == ["battlefield"]:
            return ("creature" in predicate.get("types_all", ())
                    or predicate.get("types_any") == ["creature"])
    return False


def is_permanent_target_list(targets):
    """Return True when targets binds one battlefield permanent slot."""
    if targets == ["creature"]:
        return True
    if len(targets) != 1 or not isinstance(targets[0], dict):
        return False
    predicate = (targets[0].get("object") or {}).get("predicate")
    return isinstance(predicate, dict) and predicate.get("zones") == ["battlefield"]


def _schema_version(context):
    return context.schema_version if context is not None else 1


def _validate_cardinality(schema, *, version, allow_up_to):
    has_count = "count" in schema
    has_up_to = "up_to" in schema
    if has_count == has_up_to:
        if has_up_to:
            raise PackError("Target schema cannot declare both count and up_to")
        raise PackError("Targeted action requires one exact declared occurrence")
    if has_count:
        count = schema["count"]
        if type(count) is not int or not 1 <= count <= 2**16 - 1:
            raise PackError("Target count must be a positive 16-bit integer")
        return {"fixed": count}
    if not allow_up_to or version < 6:
        raise PackError("Optional up_to target cardinality requires schema version 6+")
    up_to = schema["up_to"]
    if type(up_to) is not int or not 1 <= up_to <= 2**16 - 1:
        raise PackError("Target up_to bound must be a positive 16-bit integer")
    return {"range": {"minimum": 0, "maximum": up_to}}


def _validate_player_domain(schema, *, version, cardinality_keys):
    """Validate and lower player-zone target schemas with closed player_relation values.

    Returns ``(requirement, count_spec)`` or raises ``PackError`` (fail-closed) when
    the relation has no native ``TargetRequirement`` representation in the requested
    schema version.
    """
    allowed = {"categories", "zones", "player_relation"} | cardinality_keys
    if set(schema) != allowed:
        raise PackError(f"Unsupported target schema fields {sorted(schema)}")
    relation = schema["player_relation"]
    if type(relation) is not str:
        raise PackError("player_relation must be a string")
    if relation == "any":
        if version < 4:
            raise PackError("player_relation 'any' requires schema version 4+")
        return "player"
    if relation in ("opponent", "opponents"):
        if version < 6:
            raise PackError(f"player_relation {relation!r} requires schema version 6+")
        return "opponent_player"
    if relation == "you":
        raise PackError("player_relation 'you' requires a controller-only TargetRequirement in rules-runtime")
    raise PackError(f"Unsupported player_relation {relation!r}")


def _match_simple_target(context, schema):
    """Match exact non-object or canonical shorthand target schemas."""
    version = _schema_version(context)
    if schema == ANY_TARGET:
        return "any_target"
    if version >= 6 and schema == PERMANENT_OR_PLAYER:
        return "permanent_or_player"
    if schema == ONE_PLAYER:
        return "player"
    if (schema.get("zones") == ["player"] and schema.get("categories") == ["player"]
            and schema.get("count") == 1 and set(schema) == {"zones", "categories", "count", "player_relation"}):
        return _validate_player_domain(schema, version=version, cardinality_keys={"count"})
    if schema == ONE_CREATURE:
        return "creature"
    if version >= 5 and schema == ONE_DEFENDER:
        query = ObjectQuerySpec(zones=("battlefield",), types_all=("creature",), keywords_all=("defender",))
        predicate = lower_object_predicate(query.to_dict(), schema_version=version, allow_keywords=True)
        return {"object": {"predicate": predicate}}
    if schema == ONE_STACK_SPELL:
        return {"stack_spell": {"exclude_self": True}}
    if version >= 5 and schema == {**ONE_STACK_SPELL, "types_none": ["creature"]}:
        query = ObjectQuerySpec(zones=("stack",), excluded_types=("creature",))
        predicate = lower_object_predicate(query.to_dict(), schema_version=version)
        return {"stack_spell": {"exclude_self": True, "predicate": predicate}}
    if schema == EQUIP_CREATURE:
        predicate = lower_object_predicate(ObjectQuerySpec(types_all=("creature",)).to_dict(),
                                           zones=["battlefield"], controller="context_controller")
        return {"object": {"predicate": predicate}}
    return None


def _validate_object_domain(context, schema, *, allow_up_to=False, allow_distinct_controllers=False):
    """Single shared validator for object-domain target schemas and grouped roles.

    Returns ``(requirement, count_spec, distinct_controllers)``.
    """
    if not isinstance(schema, dict):
        raise PackError("Targeted action requires a typed target schema mapping")
    version = _schema_version(context)
    count_spec = _validate_cardinality(schema, version=version, allow_up_to=allow_up_to)
    cardinality_keys = {"count"} if "count" in schema else {"up_to"}
    zones = schema.get("zones")
    categories = schema.get("categories")
    if "player_relation" in schema and zones == ["player"] and categories == ["player"]:
        return (
            _validate_player_domain(schema, version=version, cardinality_keys=cardinality_keys),
            count_spec,
            False,
        )
    optional = set(_BASE_OPTIONAL_FIELDS)
    if version >= 6:
        optional.update(_V6_CHARACTERISTIC_FIELDS)
        if allow_distinct_controllers:
            optional.add("distinct_controllers")
    owner = schema.get("owner_relation", "any")
    relation = schema.get("controller_relation", schema.get("controller", "any"))
    actual = set(schema)
    required = _REQUIRED_FIELDS | cardinality_keys
    if (not required <= actual or not actual <= required | optional
            or owner not in {"any", "you"}
            or {"controller_relation", "controller"} <= actual
            or relation not in _CONTROLLER_MAP):
        raise PackError(f"Unsupported target schema fields {sorted(schema)}")
    types = schema.get("types_any", [])
    subtypes = schema.get("subtypes_any", [])
    supertypes = schema.get("supertypes_any", [])
    exclude_source = schema.get("source_exclusion", False)
    distinct_controllers = schema.get("distinct_controllers", False)
    if "distinct_controllers" in actual:
        if type(distinct_controllers) is not bool or zones != ["battlefield"] or categories != ["permanent"]:
            raise PackError("distinct_controllers requires a boolean flag on a battlefield permanent domain")
    if actual & _V6_CHARACTERISTIC_FIELDS:
        if (zones != ["battlefield"] or categories != ["permanent"]
                or "subtypes_any" in actual and (
                    type(subtypes) is not list or not subtypes
                    or any(type(value) is not str or not value or value != value.strip().casefold()
                           for value in subtypes)
                    or len(set(subtypes)) != len(subtypes))
                or "supertypes_any" in actual and supertypes != ["legendary"]
                or "source_exclusion" in actual and exclude_source is not True):
            raise PackError("Unsupported battlefield target qualifier")
    excluded = schema.get("types_none", [])
    maximum = schema.get("mana_value_max")
    available_types = CARD_TYPES | {"planeswalker"} if version >= 4 else CARD_TYPES
    if "types_none" in schema and (version < 4 or excluded != ["land"] or zones != ["battlefield"]):
        raise PackError("Only exact nonland battlefield exclusion is admitted")
    bounded_type = types == ["creature"] or (version >= 5 and types == ["artifact", "creature"])
    if "mana_value_max" in schema and (
        version < 4 or owner != "you" or zones != ["graveyard"]
        or not bounded_type or type(maximum) is not int or not 0 <= maximum < 2**32
    ):
        raise PackError("Printed mana-value ceiling requires a checked own-graveyard creature")
    if ((zones, categories) not in _OBJECT_ZONE_CATEGORIES
            or not isinstance(types, list)
            or any(type(kind) is not str or kind not in available_types for kind in types)
            or len(set(types)) != len(types)):
        raise PackError("Target domain is outside the admitted independent object groups")
    controller = _CONTROLLER_MAP[relation]
    if zones != ["battlefield"] and controller != "any":
        raise PackError("No controller relation in this target zone")
    query = ObjectQuerySpec(types_any=tuple(types), excluded_types=tuple(excluded),
                            subtypes_any=tuple(subtypes), supertypes_all=tuple(supertypes))
    predicate = lower_object_predicate(query.to_dict(), zones=zones, controller=controller,
                                       exclude_source=exclude_source, schema_version=version)
    if owner == "you":
        if version < 3 or zones != ["graveyard"] or controller != "any":
            raise PackError("Relative-owner targets require one own-graveyard slot")
        target = {"predicate": predicate}
        if maximum is not None:
            target["maximum_mana_value"] = maximum
        return {"own_graveyard": target}, count_spec, distinct_controllers
    return {"object": {"predicate": predicate}}, count_spec, distinct_controllers


def lower_target_group(context, group, *, group_id=0):
    """Validate and lower one grouped target role into the Rust TargetGroup shape."""
    if not isinstance(group, dict):
        raise PackError("Grouped target role must be a mapping")
    if type(group_id) is not int or not 0 <= group_id <= 2**16 - 1:
        raise PackError("Grouped target role requires a valid 16-bit group id")
    body = {key: value for key, value in group.items() if key != "id"}
    version = _schema_version(context)
    if "distinct_controllers" not in body and "up_to" not in body:
        simple = _match_simple_target(context, body)
        if simple is not None:
            return {"id": group_id, "requirement": simple, "count": {"fixed": 1}, "distinct_controllers": False}
    if "up_to" in body and "distinct_controllers" not in body:
        normalized_simple = {**{k: v for k, v in body.items() if k != "up_to"}, "count": 1}
        if version >= 6 and type(body["up_to"]) is int and body["up_to"] == 1 and (simple := _match_simple_target(context, normalized_simple)) is not None:
            return {"id": group_id, "requirement": simple,
                    "count": {"range": {"minimum": 0, "maximum": 1}}, "distinct_controllers": False}
    requirement, count_spec, distinct_controllers = _validate_object_domain(
        context, body, allow_up_to=True, allow_distinct_controllers=True,
    )
    return {
        "id": group_id,
        "requirement": requirement,
        "count": count_spec,
        "distinct_controllers": distinct_controllers,
    }


def lower_target_groups(context, schema):
    """Lower a grouped target schema through one shared validator.

    Preserves allocated_damage and fixed_bite_roles exact shapes first; in v6+
    also supports general groups with ``up_to`` and ``distinct_controllers``
    (e.g. Grasp of Fate).
    """
    version = _schema_version(context)
    if not isinstance(schema, dict) or "groups" not in schema or version < 4:
        raise PackError("Grouped target lowering requires a version 4+ groups schema")
    from .allocated_damage import lower_grouped_target_roles

    grouped = lower_grouped_target_roles(context, schema)
    if grouped is not None:
        return grouped
    try:
        return fixed_bite_roles(context, schema)
    except PackError:
        if version < 6:
            raise
    allowed = {"groups", "globally_distinct"}
    groups = schema["groups"]
    if (not set(schema) <= allowed or not isinstance(groups, list) or not groups
            or ("globally_distinct" in schema and type(schema["globally_distinct"]) is not bool)):
        raise PackError("Unsupported grouped target schema envelope")
    return [lower_target_group(context, group, group_id=index) for index, group in enumerate(groups)]


def lower(context, schema):
    if schema is None:
        return []
    version = _schema_version(context)
    if isinstance(schema, dict) and "groups" in schema and version >= 4:
        return lower_target_groups(context, schema)
    if not isinstance(schema, dict):
        raise PackError("Targeted action requires one exact declared occurrence")
    if "count" in schema and type(schema["count"]) is int and schema["count"] == 1 and "up_to" not in schema:
        simple = _match_simple_target(context, schema)
        if simple is not None:
            return [simple]
    requirement, count_spec, distinct_controllers = _validate_object_domain(
        context, schema, allow_up_to=(version >= 6), allow_distinct_controllers=False,
    )
    if distinct_controllers:
        raise PackError("distinct_controllers requires grouped target lowering")
    if count_spec == {"fixed": 1} or (version >= 6 and count_spec == {"range": {"minimum": 0, "maximum": 1}}):
        return [requirement]
    raise PackError("Multi-target schema requires grouped target lowering")


def fixed_mode_branches(context, schema):
    """Offline decomposition only. Result nodes still go through Effects' compiler."""
    if context.schema_version < 4 or not isinstance(schema, dict):
        raise PackError("Native mode entry requires one declared mode from a bounded domain")
    allowed_keys = {"mode_count", "modes", "min_modes", "max_modes"}
    if not {"mode_count", "modes"} <= set(schema) <= allowed_keys:
        raise PackError("Native mode entry requires one declared mode from a bounded domain")
    count = schema["mode_count"]
    min_modes = schema.get("min_modes", count)
    max_modes = schema.get("max_modes", count)
    if (type(count) is not int or type(min_modes) is not int or type(max_modes) is not int
            or not isinstance(schema["modes"], dict)
            or len(schema["modes"]) < 2 or len(schema["modes"]) > 16
            or min_modes < 1 or max_modes > len(schema["modes"]) or min_modes > max_modes
            or not min_modes <= count <= max_modes
            or (count != 1 and context.schema_version < 6)):
        raise PackError("Native mode entry requires one declared mode from a bounded domain")
    modes = schema["modes"]
    if set(modes) != {f"mode_{ordinal}" for ordinal in range(1, len(modes) + 1)}:
        raise PackError("Native mode declaration lost its exact source order")
    branches = []
    for ordinal in range(1, len(modes) + 1):
        mode = modes[f"mode_{ordinal}"]
        if (not isinstance(mode, dict) or type(mode.get("effects")) is not list or not mode["effects"]
                or type(mode.get("mechanics")) is not list or not mode["mechanics"]
                or any(type(name) is not str or not name for name in mode["mechanics"])):
            raise PackError("Mode result is outside the exact ordered authoring shape")
        target = {field: value for field, value in mode.items() if field not in {"effects", "mechanics"}}
        if context.schema_version >= 5 and target == {"groups": []}:
            target = {}
        branches.append({
            "mode_id": ordinal - 1,
            "targets": lower(context, target or None),
            "authoring_effects": mode["effects"],
        })
    return branches


def fixed_bite_roles(context, schema):
    """Normalize the exact two independent Bite Down roles without dropping a type."""
    source = {"id": "fighter", "count": 1, "categories": ["permanent"], "zones": ["battlefield"],
              "controller_relation": "you", "types_any": ["creature"]}
    recipient = {"id": "recipient", "count": 1, "categories": ["permanent"], "zones": ["battlefield"],
                 "controller_relation": "opponent", "types_any": ["creature", "planeswalker"]}
    if context.schema_version < 4 or schema != {"groups": [source, recipient]}:
        raise PackError("The grouped native damage requires its two exact declared roles")
    return [
        _validate_object_domain(context, {key: value for key, value in group.items() if key != "id"})[0]
        for group in (source, recipient)
    ]
