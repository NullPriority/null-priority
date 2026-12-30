"""Normalize the checked ObjectQuerySpec subset into one shared native predicate."""

from dataclasses import fields

from quorune.object_predicate import ObjectQuerySpec

from .context import CARD_TYPES, COLORS, KEYWORDS, PackError


_CONTEXT_RELATIONS = {None: "any", "$controller": "context_controller", "$source.controller": "context_controller"}
_SUPPORTED_QUERY_FIELDS = {
    "zones", "controller", "types_all", "types_any", "subtypes_any", "supertypes_all",
    "colors_all", "numeric_characteristic", "exclude_ref", "_serialization_version",
}
_NATIVE_ZONES = frozenset(("library", "hand", "battlefield", "graveyard", "exile", "stack", "command"))
_NATIVE_RELATIONS = frozenset(("any", "context_controller", "opponent"))


def _zone_domain(query, supplied):
    if supplied is not None and (not isinstance(supplied, (list, tuple)) or
                                 any(type(zone) is not str for zone in supplied)):
        raise PackError("invalid predicate zone binding")
    inferred = list(query.zones)
    requested = list(supplied) if supplied is not None else inferred
    if (inferred and inferred != requested or not requested or len(set(requested)) != len(requested)
            or not set(requested) <= _NATIVE_ZONES):
        raise PackError("unsupported or changed object predicate zone scope")
    return requested


def _bound_power(query, supplied):
    derived = None
    if query.numeric_characteristic is not None:
        numeric = query.numeric_characteristic.to_dict()
        if (set(numeric) != {"characteristic", "comparison", "value"} or numeric["characteristic"] != "power"
                or numeric["comparison"] not in {"at_least", "at_most"}):
            raise PackError("only bounded typed power comparisons are supported")
        derived = {numeric["comparison"]: numeric["value"]}
    if supplied is not None and (not isinstance(supplied, dict) or len(supplied) != 1
                                 or derived is not None and supplied != derived):
        raise PackError("inconsistent external power qualifier")
    bound = supplied if supplied is not None else derived
    if bound is not None and any(key not in {"at_least", "at_most"}
                                 or type(value) is not int or not -(2**31) <= value < 2**31
                                 for key, value in bound.items()):
        raise PackError("unsupported or out-of-range native power bound")
    return bound


def lower_object_predicate(spec, *, zones=None, controller=None, power=None, exclude_source=None,
                           schema_version=3, allow_token=False, allow_keywords=False):
    """Translate typed source qualifiers while preserving all other field defaults."""
    if not isinstance(spec, dict):
        raise PackError("object predicate must contain a typed V2 mapping")
    try:
        query = ObjectQuerySpec.from_dict(spec)
    except (TypeError, ValueError) as error:
        raise PackError("invalid stock typed object predicate") from error
    if query.to_dict() != spec:
        raise PackError("object predicate does not match its declared codec")
    defaults = ObjectQuerySpec()
    supported = _SUPPORTED_QUERY_FIELDS | {"excluded_types"} if schema_version >= 4 else _SUPPORTED_QUERY_FIELDS
    if schema_version >= 5 and allow_token:
        supported = supported | {"token"}
    if schema_version >= 5 and allow_keywords:
        supported = supported | {"keywords_all"}
    unsupported = sorted(field.name for field in fields(query) if field.name not in supported
                         and getattr(query, field.name) != getattr(defaults, field.name))
    if unsupported:
        raise PackError(f"unsupported object predicate fields {unsupported}")
    if query.controller not in _CONTEXT_RELATIONS:
        raise PackError("unsupported stock controller relation")
    inferred_controller = _CONTEXT_RELATIONS[query.controller]
    relation = inferred_controller if controller is None else controller
    if relation not in _NATIVE_RELATIONS or query.controller is not None and relation != inferred_controller:
        raise PackError("unsupported or changed predicate controller relation")
    inferred_exclusion = query.exclude_ref is not None
    if query.exclude_ref not in (None, "$source", "$source.ref") or (
        exclude_source is not None and (type(exclude_source) is not bool or inferred_exclusion and not exclude_source)
    ):
        raise PackError("unsupported exact source exclusion")
    if (not set(query.types_all).union(query.types_any, query.excluded_types) <= CARD_TYPES.union(("planeswalker", "battle"))
            or not set(query.colors_all) <= set(COLORS).difference(("C",))
            or query.supertypes_all not in ((), ("legendary",))):
        raise PackError("unsupported object predicate characteristic qualifier")
    result = {
        "zones": _zone_domain(query, zones), "controller": relation, "types_all": list(query.types_all),
        "types_any": list(query.types_any), "subtypes_any": list(query.subtypes_any),
        "colors_all": [COLORS[color] for color in query.colors_all],
        "legendary": True if query.supertypes_all else None, "power": _bound_power(query, power),
        "exclude_source": inferred_exclusion if exclude_source is None else exclude_source,
    }
    if query.excluded_types:
        result["types_none"] = list(query.excluded_types)
    if query.token is not None:
        result["token"] = query.token
    if query.keywords_all:
        names = [keyword.casefold() for keyword in query.keywords_all]
        if len(set(names)) != len(names) or any(keyword not in KEYWORDS for keyword in names):
            raise PackError("unsupported or repeated native keyword qualifier")
        result["keywords_all"] = [KEYWORDS[keyword] for keyword in names]
    return result
