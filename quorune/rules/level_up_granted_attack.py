"""Granted source-attack doubling with a subsequent current-or-LKI power check."""
from collections.abc import Mapping
from ..native_rules import native
native_level_up_power_qualifies = native.native_level_up_power_qualifies
from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..counter_names import existing_counter_amount_descriptor
from ..replacement.immutable import FrozenMap
from ..scalar_effect_amount_model import ScalarAmountOrigin,ScalarEffectAmountSpec

CAPABILITY='ability.grant.attack_double_source_counter_power_draw'
MECHANIC='granted-attack-double-counter-power-draw'
TEMPLATE='granted-attack-double-source-counter-power-draw-v1'
FIELD='granted_power_threshold_v1'
DEPENDENCIES=(CAPABILITY,'counter.producer.named_doubling','counter.producer.fixed_effect',
              'quantity_expression.scalar_effect_amount','zone.draw.library_to_hand',
              'trigger.effect.fixed_event','trigger.placement.apnap')
QUEST_VERSION = 2
QUEST_CAPABILITY = "counter.resolution.combat_quest_threshold_draw"
QUEST_MECHANIC = "combat-quest-threshold-draw"
QUEST_TEMPLATE = "combat-quest-threshold-draw-v1"
QUEST_DEPENDENCIES = (
    QUEST_CAPABILITY, "counter.producer.fixed_effect", "counter.placement.quantity_replacement",
    "quantity_expression.scalar_effect_amount", "zone.draw.library_to_hand",
    "trigger.effect.fixed_event", "trigger.event.normalized_damage", "trigger.placement.apnap",
)


def condition():return {'field':'card','op':'eq','value':'$source.ref'}


def effects():
    return ({'op':'place_counters','card':'$source.zone_object','counter':'+1/+1',
             'amount':existing_counter_amount_descriptor(),'source':'$source'},
            {'op':'draw','player':'$controller','count':1,'private':True,FIELD:{'schema_version':1,
                'threshold':10,'amount':ScalarEffectAmountSpec(ScalarAmountOrigin.SOURCE,characteristic='power').to_dict()}})


def quest_condition():
    return {"all": [
        {"field": "source_controller", "op": "eq", "value": "$source.controller"},
        {"field": "target_kind", "op": "eq", "value": "player"},
        {"field": "combat", "op": "truthy", "value": True},
        {"field": "source_types", "op": "contains_any", "value": ["creature"]},
    ]}


def quest_effects():
    amount = ScalarEffectAmountSpec(ScalarAmountOrigin.SOURCE, counter_name="quest", schema_version=2)
    return (
        {"op": "place_counters", "card": "$source.zone_object", "counter": "quest", "amount": 1, "source": "$source"},
        {"op": "draw", "player": "$controller", "count": 1, "private": True,
         FIELD: {"schema_version": QUEST_VERSION, "threshold": 4, "amount": amount.to_dict()}},
    )


def _quest_amount_shape(data):
    return (isinstance(data, Mapping) and type(data.get("schema_version")) is int
            and data["schema_version"] == QUEST_VERSION)


def runtime_dependencies(program):
    if (QUEST_CAPABILITY in getattr(program, "capability_dependencies", ()) or QUEST_MECHANIC in program.coverage
            or any(_quest_amount_shape(effect.get(FIELD)) for effect in program.effects)):
        required = node_capabilities(program.effects, program.target_schema, program.coverage)
        if (not required or (program.event, program.active_zone) != ("damage.dealt", "battlefield")
                or FrozenMap(program.event_condition or {}) != FrozenMap(quest_condition())
                or program.cost_schema is not None or program.handlers or program.trigger_limit is not None
                or CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage
                or "one_or_more_event_batch" in program.coverage):
            raise ValueError("Combat quest draw requires one committed creature hit and its exact ordered results")
        return required
    marked = (any(FIELD in effect for effect in program.effects)
              or program.provenance.get("template_id") == TEMPLATE
              or (program.event == "creature.attacks" and CAPABILITY in program.capability_dependencies))
    if not marked:return ()
    if ((program.event,program.active_zone)!=('creature.attacks','battlefield')
            or FrozenMap(program.event_condition or {})!=FrozenMap(condition())
            or tuple(FrozenMap(e) for e in program.effects)!=tuple(FrozenMap(e) for e in effects())
            or program.target_schema is not None or program.cost_schema is not None or program.handlers
            or program.trigger_limit is not None or not program.ability_id.startswith('trigger:')
            or not {CURRENT_ABILITY_FRAGMENT_COVERAGE,MECHANIC}<=set(program.coverage)):
        raise ValueError('Granted attack doubling requires its original source and power-qualified private draw')
    return DEPENDENCIES


def node_capabilities(actual,target_schema,mechanics):
    if QUEST_MECHANIC in mechanics:
        if (target_schema is not None or len(actual) != 2
                or tuple(FrozenMap(effect) for effect in actual) != tuple(FrozenMap(effect) for effect in quest_effects())
                or not _quest_amount_shape(actual[1].get(FIELD))
                or type(actual[0].get("amount")) is not int or type(actual[1].get("count")) is not int
                or type(actual[1][FIELD].get("threshold")) is not int or actual[1].get("private") is not True):
            return ()
        return QUEST_DEPENDENCIES
    if target_schema is not None or MECHANIC not in mechanics:return ()
    return DEPENDENCIES if tuple(FrozenMap(e) for e in actual)==tuple(FrozenMap(e) for e in effects()) else ()


def bind_draw(host,item,effect):
    raw=effect.get(FIELD)
    if raw is None:return effect
    program=host.semantics.get(item.semantic_key)
    quest = _quest_amount_shape(raw)
    required = QUEST_DEPENDENCIES if quest else DEPENDENCIES
    allowed_kinds = {"triggered_ability", "triggered_ability_copy"} if quest else {"triggered_ability"}
    if (program is None or not host.semantic_program_is_current_trusted(program)
            or not runtime_dependencies(program) or not set(required)<=set(program.capability_dependencies)
            or item.context.get('currently_resolving') is not True or item.kind not in allowed_kinds):
        raise ValueError('Power-qualified draw requires its original trusted resolving trigger')
    expected = quest_effects()[1][FIELD] if quest else effects()[1][FIELD]
    if not isinstance(raw,Mapping) or FrozenMap(raw)!=FrozenMap(expected):
        raise ValueError('Power-qualified draw changed its source or threshold')
    from ..scalar_effect_amounts import resolve_scalar_effect_amount
    amount = resolve_scalar_effect_amount(host, raw["amount"], item, use_phased_source_lki=True)
    if quest:
        from ..native_rules import native
        native_combat_quest_qualifies = native.native_combat_quest_qualifies

        if not native_combat_quest_qualifies(amount):
            return None
    elif not native_level_up_power_qualifies(amount):
        return None
    return {key:value for key,value in effect.items() if key!=FIELD}
