"""Independent capability closure for complete life-total setting effects."""
from collections.abc import Mapping

from ..life_total_setting_model import (
    CONTROLLED_TOUGHNESS_LIFE_CAPABILITY, CONTROLLED_TOUGHNESS_LIFE_KIND, DOUBLE_TARGET_LIFE_KIND, LifeTotalValueSpec,
)
from ..replacement.immutable import FrozenMap

LIFE_TOTAL_SETTING_CAPABILITY='life.change.set_total'
_ANY_PLAYER = {"zones": ["player"], "categories": ["player"], "player_relation": "any", "count": 1}


def is_target_life_doubling(effect, target_schema):
    if not target_schema or type(target_schema.get("count")) is not int:
        return False
    expected = {"op": "set_life_total", "schema_version": 1, "player": "$target.0",
                "value": LifeTotalValueSpec(DOUBLE_TARGET_LIFE_KIND).to_dict()}
    return (type(effect.get("schema_version")) is int and isinstance(effect.get("value"), Mapping)
            and type(effect["value"].get("schema_version")) is int
            and FrozenMap(effect) == FrozenMap(expected) and FrozenMap(target_schema) == FrozenMap(_ANY_PLAYER))


def life_total_setting_capabilities(*,effects,target_schema,mechanic_ids):
    if len(effects)!=1 or 'cr-119-life' not in mechanic_ids:return ()
    effect=effects[0]
    base={'op','schema_version','value'}
    if (effect.get('op')!='set_life_total' or type(effect.get('schema_version')) is not int
            or effect['schema_version']!=1):return ()
    from .source_charge_life_totals import SOURCE_CHARGE_LIFE_CAPABILITY, valid_source_charge_life_instruction

    if target_schema is None and valid_source_charge_life_instruction(effect):
        return (LIFE_TOTAL_SETTING_CAPABILITY, "life.change.effect", SOURCE_CHARGE_LIFE_CAPABILITY)
    try:
        value = LifeTotalValueSpec.from_dict(effect["value"])
    except (KeyError, TypeError, ValueError):
        return ()
    if value.kind == DOUBLE_TARGET_LIFE_KIND:
        controller_double = {
            "op": "set_life_total", "schema_version": 1, "player": "$controller",
            "value": LifeTotalValueSpec(DOUBLE_TARGET_LIFE_KIND).to_dict(),
        }
        if (target_schema is None and type(effect.get("schema_version")) is int
                and isinstance(effect.get("value"), Mapping)
                and type(effect["value"].get("schema_version")) is int
                and FrozenMap(effect) == FrozenMap(controller_double)):
            return (LIFE_TOTAL_SETTING_CAPABILITY, "life.change.effect")
        if "cr-115-targets" not in mechanic_ids or not is_target_life_doubling(effect, target_schema):
            return ()
        return (LIFE_TOTAL_SETTING_CAPABILITY, "life.change.effect", "target.revalidate_resolution")
    toughness = value.kind == CONTROLLED_TOUGHNESS_LIFE_KIND
    if toughness and (effect.get("player") != "$controller" or target_schema is not None):
        return ()
    if set(effect)==base|{'scope'}:
        if effect['scope']!='all_active_players' or target_schema is not None or 'cr-101-the-magic-golden-rules' not in mechanic_ids:return ()
    elif set(effect)==base|{'player'}:
        if effect['player']=='$controller':
            if target_schema is not None:return ()
        elif effect['player']=='$target.0':
            if (dict(target_schema or {}) not in (
                    {'zones':['player'],'categories':['player'],'player_relation':'any','count':1},
                    {'zones':['player'],'categories':['player'],'player_relation':'opponent','count':1})
                    or 'cr-115-targets' not in mechanic_ids):return ()
        else:return ()
    else:return ()
    return tuple(sorted({LIFE_TOTAL_SETTING_CAPABILITY,'life.change.effect',
        *({CONTROLLED_TOUGHNESS_LIFE_CAPABILITY} if toughness else set()),
        *({'target.revalidate_resolution'} if target_schema is not None else set())}))
