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


def lower(context, schema):
    if schema is None:
        return []
    if not isinstance(schema, dict) or type(schema.get("count")) is not int or schema["count"] != 1:
        raise PackError("Targeted action requires one exact declared occurrence")
    if schema == ANY_TARGET:
        return ["any_target"]
    if schema == ONE_PLAYER:
        return ["player"]
    if schema == ONE_CREATURE:
        return ["creature"]
    if schema == ONE_STACK_SPELL:
        return [{"stack_spell": {"exclude_self": True}}]
    if schema == EQUIP_CREATURE:
        predicate = lower_object_predicate(ObjectQuerySpec(types_all=("creature",)).to_dict(),
                                           zones=["battlefield"], controller="context_controller")
        return [{"object": {"predicate": predicate}}]
    fields = {"categories", "count", "zones"}
    optional = {"types_any", "controller", "controller_relation", "owner_relation"}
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
    if ((zones, categories) not in ((["battlefield"], ["permanent"]), (["graveyard"], ["card"]), (["exile"], ["card"]))
            or not isinstance(types, list)
            or any(type(kind) is not str or kind not in CARD_TYPES for kind in types)
            or len(set(types)) != len(types)):
        raise PackError("Target domain is outside the admitted independent object groups")
    controller = {"any": "any", "you": "context_controller", "opponent": "opponent"}[relation]
    if zones != ["battlefield"] and controller != "any":
        raise PackError("No controller relation in this target zone")
    predicate = lower_object_predicate(ObjectQuerySpec(types_any=tuple(types)).to_dict(),
                                       zones=zones, controller=controller)
    if owner == "you":
        if context.schema_version != 3 or zones != ["graveyard"] or controller != "any":
            raise PackError("Relative-owner targets require one own-graveyard slot")
        return [{"own_graveyard": {"predicate": predicate}}]
    return [{"object": {"predicate": predicate}}]
