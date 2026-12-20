"""Runtime admission independently validates the sealed damaged-creature role."""
from collections.abc import Mapping
from ..damage_recipient_model import DAMAGE_PERMANENT_CAPABILITY,DAMAGE_PERMANENT_OBJECT,uses_damaged_permanent
from ..delayed_object_model import delayed_object_node_capabilities
from ..creature_subtypes import canonical_creature_subtype
from .tap_state_capability_shapes import event_next_untap_node_capabilities


DAMAGED_CREATURE_EXILE_CAPABILITY = "trigger.effect.exile_damaged_creature"
DAMAGED_CREATURE_EXILE_TEMPLATE = "exile-combat-damaged-creature-v1"
DAMAGED_CREATURE_DESTROY_CAPABILITY = "trigger.effect.destroy_damaged_creature"
DAMAGED_CREATURE_DESTROY_TEMPLATE = "destroy-combat-damaged-creature-v1"


def damaged_creature_counter_effect(counter):
    return {"op": "place_counters", "card": DAMAGE_PERMANENT_OBJECT, "source": "$source",
            "amount": 1, "counter": counter}


def damaged_creature_counter_dependencies(effects, target_schema, mechanics):
    if target_schema is not None or len(effects) != 1 or "cr-122-counters" not in mechanics:
        return ()
    effect = effects[0]
    counter = effect.get("counter")
    if (counter not in ("-1/-1", "+1/+1") or type(effect.get("amount")) is not int
            or dict(effect) != damaged_creature_counter_effect(counter)):
        return ()
    return (DAMAGE_PERMANENT_CAPABILITY, "trigger.event.normalized_damage",
            "counter.producer.fixed_event_object", "counter.producer.fixed_effect")


def damaged_creature_exile_effect():
    return {"op": "exile_permanent", "card": DAMAGE_PERMANENT_OBJECT}


def damaged_creature_exile_node_capabilities(*, effects, target_schema, mechanic_ids):
    if (target_schema is None and tuple(effects) == (damaged_creature_exile_effect(),)
            and "exile" in mechanic_ids and "cr-115-targets" not in mechanic_ids):
        return (DAMAGED_CREATURE_EXILE_CAPABILITY, DAMAGE_PERMANENT_CAPABILITY,
                "trigger.event.normalized_damage", "permanent.exile.effect")
    return ()


def damaged_creature_destroy_effect(*, regeneration_prohibited: bool = False):
    return {
        "op": "destroy",
        "card": DAMAGE_PERMANENT_OBJECT,
        **({"regeneration_prohibited": True} if regeneration_prohibited else {}),
    }


def damaged_creature_destroy_node_capabilities(*, effects, target_schema, mechanic_ids):
    if target_schema is not None or "destroy" not in mechanic_ids or "cr-115-targets" in mechanic_ids:
        return ()
    if tuple(effects) == (damaged_creature_destroy_effect(),):
        return (DAMAGED_CREATURE_DESTROY_CAPABILITY, DAMAGE_PERMANENT_CAPABILITY,
                "trigger.event.normalized_damage", "permanent.destroy.effect")
    if (tuple(effects) == (damaged_creature_destroy_effect(regeneration_prohibited=True),)
            and "regeneration-prohibition" in mechanic_ids):
        return (DAMAGED_CREATURE_DESTROY_CAPABILITY, DAMAGE_PERMANENT_CAPABILITY,
                "trigger.event.normalized_damage", "permanent.destroy.effect",
                "permanent.destroy.regeneration_prohibition")
    return ()


def _guarantees(condition,expected):
    if not isinstance(condition,Mapping):return False
    if condition==expected:return True
    if set(condition)=={'all'} and isinstance(condition['all'],(list,tuple)):
        return any(_guarantees(child,expected) for child in condition['all'])
    if set(condition)=={'any'} and isinstance(condition['any'],(list,tuple)) and condition['any']:
        return all(_guarantees(child,expected) for child in condition['any'])
    return False


def _own_damage_source(condition):
    return (
        _guarantees(condition, {"field": "source", "op": "eq", "value": "$source.ref"})
        and _guarantees(condition, {
            "field": "source_logical_object_id", "op": "eq", "value": "$source.logical_object_id",
        })
    )


def is_source_combat_damage_to_creature(condition):
    return (
        _own_damage_source(condition)
        and _guarantees(condition, {"field": "target_kind", "op": "eq", "value": "permanent"})
        and _guarantees(condition, {"field": "target_types", "op": "contains_any", "value": ["creature"]})
        and _guarantees(condition, {"field": "combat", "op": "truthy", "value": True})
    )


def _has_source_subtype(value):
    if not isinstance(value, Mapping):
        return False
    if (set(value) == {"field", "op", "value"} and value["field"] == "source_subtypes"
            and value["op"] == "contains_any" and isinstance(value["value"], (list, tuple))
            and len(value["value"]) == 1 and type(value["value"][0]) is str
            and canonical_creature_subtype(value["value"][0]) == value["value"][0]):
        return True
    if set(value) == {"all"} and isinstance(value["all"], (list, tuple)):
        return any(_has_source_subtype(child) for child in value["all"])
    if set(value) == {"any"} and isinstance(value["any"], (list, tuple)) and value["any"]:
        return all(_has_source_subtype(child) for child in value["any"])
    return False


def is_combat_damage_to_creature_by_subtype(condition):
    return (
        _guarantees(condition, {"field": "source_types", "op": "contains_any", "value": ["creature"]})
        and _has_source_subtype(condition)
        and _guarantees(condition, {"field": "target_kind", "op": "eq", "value": "permanent"})
        and _guarantees(condition, {"field": "target_types", "op": "contains_any", "value": ["creature"]})
        and _guarantees(condition, {"field": "combat", "op": "truthy", "value": True})
    )


def damage_permanent_runtime_dependencies(program):
    if not uses_damaged_permanent(program.effects):return ()
    condition=program.event_condition
    own_source = _own_damage_source(condition)
    controlled_source=_guarantees(condition,{'field':'source_controller','op':'eq','value':'$source.controller'})
    controlled_source=controlled_source and (_guarantees(condition,{'field':'source_types','op':'contains_any','value':['creature']}) or _has_source_subtype(condition))
    subtype_destroy = (
        len(program.effects) == 1
        and tuple(program.effects) == (damaged_creature_destroy_effect(regeneration_prohibited=True),)
        and is_combat_damage_to_creature_by_subtype(condition)
    )
    if (program.event!='damage.dealt' or program.active_zone!='battlefield' or program.target_schema is not None
            or not (own_source or controlled_source or subtype_destroy)
            or not _guarantees(condition,{'field':'target_kind','op':'eq','value':'permanent'})
            or not _guarantees(condition,{'field':'target_types','op':'contains_any','value':['creature']})):
        raise ValueError('Damaged-creature result requires its closed source and permanent-recipient event predicates')
    counter = damaged_creature_counter_dependencies(program.effects, program.target_schema, program.coverage)
    if counter:
        if (not is_source_combat_damage_to_creature(condition) or program.cost_schema is not None
                or program.handlers or program.trigger_limit is not None):
            raise ValueError("Counter placement requires the original creature damaged in combat by the source")
        return counter
    exile = damaged_creature_exile_node_capabilities(
        effects=program.effects, target_schema=program.target_schema, mechanic_ids=program.coverage,
    )
    if exile:
        if (not is_source_combat_damage_to_creature(condition)
                or program.cost_schema is not None or program.handlers):
            raise ValueError("Exiling a damaged creature requires the source's own combat damage")
        return exile
    destroy = damaged_creature_destroy_node_capabilities(
        effects=program.effects, target_schema=program.target_schema, mechanic_ids=program.coverage,
    )
    if destroy:
        if (not (is_source_combat_damage_to_creature(condition) or subtype_destroy)
                or program.cost_schema is not None or program.handlers or program.trigger_limit is not None):
            raise ValueError("Destroying the damaged creature requires the source's own combat damage")
        return destroy
    required = event_next_untap_node_capabilities(effects=program.effects,target_schema=None,mechanic_ids=program.coverage)
    if not required:
        required=delayed_object_node_capabilities(effects=program.effects,target_schema=None,mechanic_ids=program.coverage)
        if not required or program.effects[0].get('object')!=DAMAGE_PERMANENT_OBJECT:
            raise ValueError('Damaged-creature result requires a closed delayed or next-untap action')
    return tuple(sorted({DAMAGE_PERMANENT_CAPABILITY,'trigger.event.normalized_damage',*required}))
