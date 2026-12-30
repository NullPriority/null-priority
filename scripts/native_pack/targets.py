"""Lower the closed target domains shared by the native action and result owners."""

from quorune.compiler.direct_target import permanent_target_schema
from quorune.object_predicate import ObjectQuerySpec
from .context import CARD_TYPES, PackError
from .predicates import lower_object_predicate

ANY_TARGET = {"zones": ["player", "battlefield"], "categories": ["player", "permanent"],
              "predicate": "damageable", "count": 1}
ONE_PLAYER = {"zones": ["player"], "categories": ["player"], "count": 1}
ONE_CREATURE = permanent_target_schema(types_any=("creature",))
ONE_STACK_SPELL = {"zones": ["stack"], "categories": ["spell"], "source_exclusion": True, "count": 1}
EQUIP_CREATURE = {"categories": ["permanent"], "controller": "you", "count": 1,
                  "creature": True, "zones": ["battlefield"]}
ONE_DEFENDER = {"categories": ["permanent"], "count": 1, "keywords_all": ["defender"],
                "types_all": ["creature"], "zones": ["battlefield"]}


def lower(context, schema):
    if schema is None:
        return []
    if isinstance(schema, dict) and "groups" in schema and context.schema_version >= 4:
        return fixed_bite_roles(context, schema)
    if not isinstance(schema, dict) or type(schema.get("count")) is not int or schema["count"] != 1:
        raise PackError("Targeted action requires one exact declared occurrence")
    if schema == ANY_TARGET:
        return ["any_target"]
    if schema == ONE_PLAYER or (
        context.schema_version >= 5 and schema == {**ONE_PLAYER, "player_relation": "any"}
    ):
        return ["player"]
    if context is not None and context.schema_version >= 6 and schema == {**ONE_PLAYER, "player_relation": "opponent"}:
        return ["opponent_player"]
    if schema == ONE_CREATURE:
        return ["creature"]
    if context.schema_version >= 5 and schema == ONE_DEFENDER:
        query = ObjectQuerySpec(zones=("battlefield",), types_all=("creature",), keywords_all=("defender",))
        predicate = lower_object_predicate(query.to_dict(), schema_version=context.schema_version,
                                           allow_keywords=True)
        return [{"object": {"predicate": predicate}}]
    if schema == ONE_STACK_SPELL:
        return [{"stack_spell": {"exclude_self": True}}]
    if context.schema_version >= 5 and schema == {**ONE_STACK_SPELL, "types_none": ["creature"]}:
        query = ObjectQuerySpec(zones=("stack",), excluded_types=("creature",))
        predicate = lower_object_predicate(query.to_dict(), schema_version=context.schema_version)
        return [{"stack_spell": {"exclude_self": True, "predicate": predicate}}]
    if schema == EQUIP_CREATURE:
        predicate = lower_object_predicate(ObjectQuerySpec(types_all=("creature",)).to_dict(),
                                           zones=["battlefield"], controller="context_controller")
        return [{"object": {"predicate": predicate}}]
    fields = {"categories", "count", "zones"}
    optional = {"types_any", "types_none", "controller", "controller_relation", "owner_relation", "mana_value_max"}
    characteristic_fields = {"subtypes_any", "supertypes_any", "source_exclusion"}
    if context.schema_version >= 6:
        optional.update(characteristic_fields)
    owner = schema.get("owner_relation", "any")
    relation = schema.get("controller_relation", schema.get("controller", "any"))
    actual = set(schema)
    if (not fields <= actual or not actual <= fields | optional
            or owner not in {"any", "you"}
            or {"controller_relation", "controller"} <= actual
            or relation not in {"any", "you", "opponent"}):
        raise PackError(f"Unsupported target schema fields {sorted(schema)}")
    zones = schema["zones"]
    categories = schema["categories"]
    types = schema.get("types_any", [])
    subtypes = schema.get("subtypes_any", [])
    supertypes = schema.get("supertypes_any", [])
    exclude_source = schema.get("source_exclusion", False)
    if actual & characteristic_fields:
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
    available_types = CARD_TYPES | {"planeswalker"} if context.schema_version >= 4 else CARD_TYPES
    if "types_none" in schema and (context.schema_version < 4 or excluded != ["land"] or zones != ["battlefield"]):
        raise PackError("Only exact nonland battlefield exclusion is admitted")
    bounded_type = types == ["creature"] or (context.schema_version >= 5 and types == ["artifact", "creature"])
    if "mana_value_max" in schema and (
        context.schema_version < 4 or owner != "you" or zones != ["graveyard"]
        or not bounded_type or type(maximum) is not int or not 0 <= maximum < 2**32
    ):
        raise PackError("Printed mana-value ceiling requires a checked own-graveyard creature")
    if ((zones, categories) not in ((["battlefield"], ["permanent"]), (["graveyard"], ["card"]), (["exile"], ["card"]))
            or not isinstance(types, list)
            or any(type(kind) is not str or kind not in available_types for kind in types)
            or len(set(types)) != len(types)):
        raise PackError("Target domain is outside the admitted independent object groups")
    controller = {"any": "any", "you": "context_controller", "opponent": "opponent"}[relation]
    if zones != ["battlefield"] and controller != "any":
        raise PackError("No controller relation in this target zone")
    query = ObjectQuerySpec(types_any=tuple(types), excluded_types=tuple(excluded),
                            subtypes_any=tuple(subtypes), supertypes_all=tuple(supertypes))
    predicate = lower_object_predicate(query.to_dict(), zones=zones, controller=controller,
                                       exclude_source=exclude_source, schema_version=context.schema_version)
    if owner == "you":
        if context.schema_version < 3 or zones != ["graveyard"] or controller != "any":
            raise PackError("Relative-owner targets require one own-graveyard slot")
        target = {"predicate": predicate}
        if maximum is not None:
            target["maximum_mana_value"] = maximum
        return [{"own_graveyard": target}]
    return [{"object": {"predicate": predicate}}]


def fixed_mode_branches(context, schema):
    """Offline decomposition only. Result nodes still go through Effects' compiler."""
    if (context.schema_version < 4 or not isinstance(schema, dict)
            or set(schema) != {"mode_count", "modes"} or type(schema["mode_count"]) is not int
            or schema["mode_count"] != 1 or not isinstance(schema["modes"], dict)
            or len(schema["modes"]) < 2 or len(schema["modes"]) > 16):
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
        target
        for group in (source, recipient)
        for target in lower(context, {key: value for key, value in group.items() if key != "id"})
    ]
