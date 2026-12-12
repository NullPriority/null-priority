from __future__ import annotations

"""Two complete target schemas selected by one sealed Kicker decision."""

from collections.abc import Mapping
from copy import deepcopy

from .resolution_characteristic_wire import CHARACTERISTIC_OPERATION
from .target_cardinality import AnnouncedTargetCardinality, validate_selected_target_count

KICKED_TARGET_REPLACEMENT_CAPABILITY='resolution.effect.kicker_target_replacement'
UNRESTRICTED_KICKED_REPLACEMENT_VERSION = 2
_OPTIONAL_TARGETS = AnnouncedTargetCardinality(selection="up_to", parameter="any_number", schema_version=2)


def _fixed_target_schema(schema):
    return (isinstance(schema, Mapping) and type(schema.get("count")) is int and 1 <= schema["count"] <= 6
            and not set(schema) & {"groups", "modes", "count_parameter", "min", "max", "minimum", "maximum",
                                   "up_to", "id", "group", "effects"})


def validate_kicked_target_replacement_binding(value):
    if not isinstance(value,Mapping) or set(value)!={'schema_version','normal','kicked'}:
        raise ValueError('Kicked target replacement fields are malformed')
    if type(value['schema_version']) is not int or value['schema_version'] not in {1, UNRESTRICTED_KICKED_REPLACEMENT_VERSION}:
        raise ValueError('Kicked target replacement version is malformed')
    normal, kicked = value["normal"], value["kicked"]
    if not _fixed_target_schema(normal):
        raise ValueError("Kicked target replacement requires a complete fixed normal target schema")
    if value["schema_version"] == UNRESTRICTED_KICKED_REPLACEMENT_VERSION:
        if (normal["count"] != 1 or not isinstance(kicked, Mapping) or "count" in kicked
                or AnnouncedTargetCardinality.from_dict(kicked.get("count_parameter")) != _OPTIONAL_TARGETS
                or {**{key: child for key, child in kicked.items() if key != "count_parameter"},
                    "count": 1} != normal):
            raise ValueError("Unrestricted Kicker targets must retain the normal target predicate")
    elif not _fixed_target_schema(kicked):
        raise ValueError("Kicked target replacement requires a complete fixed kicked target schema")
    if value['normal']==value['kicked']:raise ValueError('Kicked target replacement must change its target contract')
    return value


def bound_kicked_replacement_schema(value,kicked):
    validate_kicked_target_replacement_binding(value)
    if type(kicked) is not bool:raise ValueError('Kicked target replacement requires a sealed boolean')
    return deepcopy(value['kicked' if kicked else 'normal'])


def _references(value):
    if isinstance(value,str):return {value} if value.startswith('$target') else set()
    if isinstance(value,Mapping):return {r for child in value.values() for r in _references(child)}
    if isinstance(value,(list,tuple)):return {r for child in value for r in _references(child)}
    return set()


def _validate_unrestricted_result(normal, kicked):
    if len(normal) != 1 or len(kicked) != 1:
        raise ValueError("Unrestricted Kicker targets require one characteristic result per branch")
    original, replacement = normal[0], kicked[0]
    keyword = original.get("keyword")
    validate_selected_target_count(replacement.get("maximum_targets"))
    if (type(keyword) is not str or original != {
            "op": "grant_keyword_until_end_of_turn", "card": "$target.0", "keyword": keyword,
        } or not isinstance(replacement.get("keywords"), (list, tuple))
        or replacement != {
            "op": CHARACTERISTIC_OPERATION, "schema_version": 6, "cards": "$targets",
            "maximum_targets": replacement["maximum_targets"], "announced_target_count": True,
            "power": 0, "toughness": 0, "keywords": replacement["keywords"],
        } or tuple(replacement["keywords"]) != (keyword,)):
        raise ValueError("Unrestricted Kicker targets must retain the same keyword grant")


def validate_kicked_target_replacement_instruction(effect):
    from .resolution_conditions import KickedCastCondition,cast_fact_result_is_fixed
    if (not isinstance(effect,Mapping) or set(effect)!={'op','schema_version','player','condition','cast_fact',
            'effects','mechanic_ids','otherwise_effects','otherwise_mechanic_ids','target_binding'}
            or effect.get('op')!='apply_if_public_condition' or type(effect.get('schema_version')) is not int
            or effect['schema_version']!=11 or effect['condition']!=KickedCastCondition().to_dict()
            or not(type(effect['cast_fact']) is bool or effect['cast_fact']=='$context.kicked')
            or type(effect['player']) is not str or not effect['player']):
        raise ValueError('Kicked target replacement identity is malformed')
    binding=validate_kicked_target_replacement_binding(effect['target_binding'])
    for key,ids,schema in [('effects','mechanic_ids',binding['kicked']),('otherwise_effects','otherwise_mechanic_ids',binding['normal'])]:
        values=effect[key];mechanics=effect[ids]
        if (not isinstance(mechanics,(list,tuple)) or not mechanics
                or any(type(v) is not str or not v for v in mechanics) or len(mechanics)!=len(set(mechanics))
                or not isinstance(values,(list,tuple)) or not 1<=len(values)<=4
                or any(not isinstance(v,Mapping) or v.get('op')=='apply_if_public_condition' for v in values)
                or not _references(values) or not _references(values)<={'$target.0','$targets'}
                or schema.get('count', 2)>1 and _references(values)!={'$targets'}
                or not cast_fact_result_is_fixed(values,mechanics,allow_targeted_damage_source=True)):
            raise ValueError('Kicked replacement branch has an unrepresented target or result')
    if binding["schema_version"] == UNRESTRICTED_KICKED_REPLACEMENT_VERSION:
        _validate_unrestricted_result(effect["otherwise_effects"], effect["effects"])
    return KickedCastCondition(),tuple(effect['effects'])
