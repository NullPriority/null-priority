"""Independent capability closure for complete life-total setting effects."""
from collections.abc import Mapping

from ..life_total_setting_model import (
    CONTROLLED_TOUGHNESS_LIFE_CAPABILITY, CONTROLLED_TOUGHNESS_LIFE_KIND,
    DOUBLE_RECIPIENT_LIFE_KIND, DOUBLE_TARGET_LIFE_CAPABILITY, LifeTotalValueSpec,
)

LIFE_TOTAL_SETTING_CAPABILITY='life.change.set_total'


def life_total_setting_descriptor_dependencies(effect):
    value = effect.get("value")
    if isinstance(value, Mapping):
        if value.get("kind") == CONTROLLED_TOUGHNESS_LIFE_KIND:
            return (LIFE_TOTAL_SETTING_CAPABILITY, CONTROLLED_TOUGHNESS_LIFE_CAPABILITY)
        if value.get("kind") == DOUBLE_RECIPIENT_LIFE_KIND:
            return (LIFE_TOTAL_SETTING_CAPABILITY, DOUBLE_TARGET_LIFE_CAPABILITY)
    return ()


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
    double_target = value.kind == DOUBLE_RECIPIENT_LIFE_KIND
    if double_target and (
        effect.get("player") != "$target.0"
        or not isinstance(target_schema, Mapping)
        or type(target_schema.get("count")) is not int
        or dict(target_schema) != {"zones": ["player"], "categories": ["player"],
                                         "player_relation": "any", "count": 1}
    ):
        return ()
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
        *({DOUBLE_TARGET_LIFE_CAPABILITY} if double_target else set()),
        *({'target.revalidate_resolution'} if target_schema is not None else set())}))
