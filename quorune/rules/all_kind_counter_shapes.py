from __future__ import annotations

from collections.abc import Mapping
from ..replacement.immutable import immutable_fingerprint
from ..target_cardinality import validate_selected_target_count

ALL_KIND_COUNTER_CAPABILITY='counter.producer.all_kind_doubling'
ALL_KIND_COUNTER_MECHANIC='all-kind-counter-doubling'
PLAYER_ALL_KIND_COUNTER_CAPABILITY = "counter.producer.player_all_kind_doubling"
PLAYER_ALL_KIND_COUNTER_MECHANIC = "player-all-kind-counter-doubling"
PLAYER_ALL_KIND_COUNTER_OPERATION = "double_counters_on_controller"

COUNTER_KINDS_CAST_COPY_CAPABILITY = "stack.copy.controller_permanent_counter_kinds"
COUNTER_KINDS_CAST_COPY_MECHANIC = "counter-kinds-cast-copy"
COUNTER_KINDS_CAST_COPY_FIELD = "counter_kinds_cast_copy"
COUNTER_KINDS_CAST_COPY_COUNT_FIELD = "_counter_kinds_cast_copy_count"
COUNTER_KINDS_CAST_COPY_TEMPLATE_ID = "self-cast-counter-kinds-copy-v1"
COUNTER_KINDS_CAST_COPY_DEPENDENCIES = (
    COUNTER_KINDS_CAST_COPY_CAPABILITY,
    "stack.copy.cast_event_spell",
    "trigger.event.normalized_spell_cast",
    "trigger.effect.fixed_event",
    "trigger.placement.apnap",
)


def controller_permanent_counter_kinds(state, controller):
    """Return sorted distinct positive counter kinds on permanents controlled by ``controller``."""
    if type(controller) is not str or not controller or controller not in state.players:
        raise ValueError("Counter-kind cast copy requires its current known controller")
    kinds = set()
    for card in state.cards.values():
        if (getattr(card, "zone", None) != "battlefield"
                or getattr(card, "phased_out", False)
                or getattr(card, "controller", None) != controller):
            continue
        counters = getattr(card, "counters", None)
        if counters is None:
            continue
        if not isinstance(counters, Mapping):
            raise ValueError("Permanent counter map must be a mapping")
        for kind, amount in counters.items():
            if type(kind) is not str or not kind or type(amount) is not int or amount < 0:
                raise ValueError("Permanent counter entries require named nonnegative integer counts")
            if amount > 0:
                kinds.add(kind)
    return tuple(sorted(kinds))


def controller_permanent_counter_kind_count(state, controller):
    return len(controller_permanent_counter_kinds(state, controller))


def counter_kinds_cast_copy_instruction():
    return {
        "op": "choose_objects",
        "player": "$controller",
        COUNTER_KINDS_CAST_COPY_FIELD: {"schema_version": 1},
        "stack": "$context.stack",
        "copy_source": "$context.event_spell_copy_source",
    }


def counter_kinds_cast_copy_condition():
    return {
        "all": [
            {"field": "controller", "op": "eq", "value": "$source.controller"},
            {"field": "card", "op": "eq", "value": "$source.ref"},
        ]
    }


def counter_kinds_cast_copy_payload_dependencies(effect):
    if not isinstance(effect, Mapping) or COUNTER_KINDS_CAST_COPY_FIELD not in effect:
        return ()
    marker = effect[COUNTER_KINDS_CAST_COPY_FIELD]
    if (set(effect) != set(counter_kinds_cast_copy_instruction())
            or not isinstance(marker, Mapping) or set(marker) != {"schema_version"}
            or type(marker["schema_version"]) is not int or marker["schema_version"] != 1
            or dict(effect) != counter_kinds_cast_copy_instruction()):
        raise ValueError("Counter-kind cast copy requires one closed self-cast copy instruction")
    return COUNTER_KINDS_CAST_COPY_DEPENDENCIES


def counter_kinds_cast_copy_program_dependencies(program):
    if not any(isinstance(effect, Mapping) and COUNTER_KINDS_CAST_COPY_FIELD in effect for effect in program.effects):
        return ()
    from ..replacement.immutable import FrozenMap

    if (len(program.effects) != 1 or program.target_schema is not None
            or program.cost_schema is not None
            or getattr(program, "handlers", ())
            or getattr(program, "trigger_limit", None) is not None
            or program.event != "spell.cast" or program.active_zone != "stack"
            or FrozenMap(program.event_condition or {}) != FrozenMap(counter_kinds_cast_copy_condition())):
        raise ValueError("Counter-kind cast copy requires the actual source spell cast")
    return counter_kinds_cast_copy_payload_dependencies(program.effects[0])


def counter_kinds_cast_copy_node_capabilities(*, effects, target_schema, mechanic_ids=(), cost_schema=None):
    if target_schema is not None or cost_schema is not None or len(effects) != 1:
        return ()
    try:
        return counter_kinds_cast_copy_payload_dependencies(effects[0])
    except (TypeError, ValueError, KeyError):
        return ()


def decode_resolving_counter_kinds_cast_copy(effect, *, actor, trigger_ref):
    from .event_spell_copy_source import EventSpellCopySource

    marker = effect.get(COUNTER_KINDS_CAST_COPY_FIELD) if isinstance(effect, Mapping) else None
    if (not isinstance(effect, Mapping) or set(effect) != set(counter_kinds_cast_copy_instruction())
            or effect.get("op") != "choose_objects" or effect.get("player") != actor
            or not isinstance(marker, Mapping) or set(marker) != {"schema_version"}
            or type(marker["schema_version"]) is not int or marker["schema_version"] != 1):
        raise ValueError("Counter-kind cast copy requires its exact resolving instruction and current actor")
    source = EventSpellCopySource.from_dict(effect["copy_source"])
    if (source.item().kind != "spell" or source.item().ref != effect["stack"]
            or source.item().ref == trigger_ref):
        raise ValueError("Counter-kind cast copy requires the actual original spell, separate from its trigger")
    return source


def bind_counter_kinds_cast_copy_instruction(host, item, effect):
    if not isinstance(effect, Mapping) or COUNTER_KINDS_CAST_COPY_FIELD not in effect:
        return effect
    decode_resolving_counter_kinds_cast_copy(effect, actor=item.controller, trigger_ref=item.ref)
    count = controller_permanent_counter_kind_count(host.state, item.controller)
    return {**dict(effect), COUNTER_KINDS_CAST_COPY_COUNT_FIELD: count}


def capture_counter_kinds_cast_copy_source(host, source, event):
    if (source.zone != "stack" or not isinstance(event, Mapping)
            or event.get("card") != source.ref or event.get("controller") != source.controller):
        raise ValueError("Counter-kind cast copy requires its actual source spell cast")
    item = next((row for row in host.state.stack if row.ref == event.get("stack")), None)
    if (item is None or item.kind != "spell" or item.card_object_id != source.object_id
            or item.controller != source.controller
            or event.get("logical_object_id") != source.logical_object_id):
        raise ValueError("Counter-kind cast copy source changed its spell object or incarnation")
    from .event_spell_copy import capture_event_spell_copy_source

    return capture_event_spell_copy_source(host, item)


def player_all_kind_counter_effect():
    return {"op": PLAYER_ALL_KIND_COUNTER_OPERATION, "schema_version": 1, "source": "$source"}


def validate_player_all_kind_counter_effect(effect, *, resolved=False):
    if not isinstance(effect, Mapping):
        raise ValueError("All-kind player counter effect is malformed")
    expected = player_all_kind_counter_effect()
    retained = dict(effect)
    if resolved:
        source = retained.get("source")
        if type(source) is not str or not source:
            raise ValueError("All-kind player counter doubling needs its original source")
        expected["source"] = source
        retained.pop("_replacement_selections", None)
        retained.pop("reason", None)
    if immutable_fingerprint(retained) != immutable_fingerprint(expected):
        raise ValueError("All-kind player counters require one exact controller effect")


def validate_all_kind_counter_effect(effect,*,resolved=False):
    fields={'op','schema_version','cards','maximum_targets','source'}
    allowed=fields|{'announced_target_count'}|({'reason','_replacement_selections'} if resolved else set())
    if not isinstance(effect,Mapping) or not fields<=set(effect) or set(effect)-allowed:raise ValueError('All-kind counter fields are malformed')
    if effect['op']!='double_counters_on_targets' or type(effect['schema_version']) is not int or effect['schema_version']!=1:raise ValueError('All-kind counter version is unsupported')
    variable=effect.get('announced_target_count') is True
    if 'announced_target_count' in effect and not variable:raise ValueError('All-kind counter cardinality marker is invalid')
    maximum=effect['maximum_targets']
    if variable and not resolved:validate_selected_target_count(maximum)
    elif type(maximum) is not int or not (maximum>=0 if variable else 1<=maximum<=6):raise ValueError('All-kind counter maximum is invalid')
    if not resolved and (effect['cards']!='$targets' or effect['source']!='$source'):raise ValueError('All-kind counters require their target set and source')
    return variable


def all_kind_counter_node_capabilities(*,effects,target_schema,mechanic_ids):
    if ALL_KIND_COUNTER_MECHANIC not in mechanic_ids or len(effects)!=1 or not isinstance(target_schema,Mapping):return ()
    try:
        if validate_all_kind_counter_effect(effects[0]):return ()
        from .fixed_homogeneous_target_set_capability_shapes import _singular_schema,_target_bounds
        if target_schema.get('count')==1 and type(target_schema['count']) is int:
            singular=dict(target_schema);maximum=1
        else:
            normalized=_singular_schema(target_schema);bounds=_target_bounds(target_schema)
            if normalized is None or normalized[1] or bounds is None:return ()
            singular=normalized[0];maximum=bounds[1]
        if effects[0]['maximum_targets']!=maximum:return ()
        from ..compiler.direct_target import DirectPermanentTargetSpec
        DirectPermanentTargetSpec.from_target_schema(singular)
        from .permanent_predicate_capability_shapes import direct_target_predicate_capabilities
        from .capabilities import MECHANIC_CAPABILITY_DEPENDENCIES
        ambient={cap for mechanic in mechanic_ids if mechanic.startswith('trigger-event-') for cap in MECHANIC_CAPABILITY_DEPENDENCIES.get(mechanic,())}
        if 'cr-603-handling-triggered-abilities' in mechanic_ids:ambient.add('trigger.placement.apnap')
        return tuple(sorted({ALL_KIND_COUNTER_CAPABILITY,'target.revalidate_resolution',*direct_target_predicate_capabilities(singular),*ambient}))
    except (ValueError,TypeError,KeyError):return ()


def all_kind_counter_payload_dependencies(value):
    if COUNTER_KINDS_CAST_COPY_FIELD in value:
        return counter_kinds_cast_copy_payload_dependencies(value)
    if value.get("op") == PLAYER_ALL_KIND_COUNTER_OPERATION:
        validate_player_all_kind_counter_effect(value)
        return (PLAYER_ALL_KIND_COUNTER_CAPABILITY,)
    if value.get('op')!='double_counters_on_targets':return ()
    validate_all_kind_counter_effect(value)
    return (ALL_KIND_COUNTER_CAPABILITY,)


def is_closed_all_kind_counter_program(program):
    if ALL_KIND_COUNTER_MECHANIC not in program.coverage:return False
    from .any_number_target_shapes import any_number_target_node_capabilities
    owner=any_number_target_node_capabilities if 'any-number-target-set' in program.coverage else all_kind_counter_node_capabilities
    required=owner(effects=program.effects,target_schema=program.target_schema,mechanic_ids=program.coverage)
    return bool(required) and set(required)<=set(program.capability_dependencies)


def all_kind_counter_component_capabilities(*,effects,target_schema,mechanic_ids):
    if COUNTER_KINDS_CAST_COPY_MECHANIC in mechanic_ids:
        return counter_kinds_cast_copy_node_capabilities(
            effects=effects, target_schema=target_schema, mechanic_ids=mechanic_ids,
        )
    if PLAYER_ALL_KIND_COUNTER_MECHANIC in mechanic_ids:
        if len(effects) != 1 or target_schema is not None:
            return ()
        try:
            validate_player_all_kind_counter_effect(effects[0])
        except (TypeError, ValueError):
            return ()
        return (PLAYER_ALL_KIND_COUNTER_CAPABILITY,)
    if ALL_KIND_COUNTER_MECHANIC not in mechanic_ids:return ()
    from .any_number_target_shapes import any_number_target_node_capabilities
    owner=any_number_target_node_capabilities if 'any-number-target-set' in mechanic_ids else all_kind_counter_node_capabilities
    return owner(effects=effects,target_schema=target_schema,mechanic_ids=mechanic_ids)
