"""Use a departed creature's sealed counters in the observing permanent's result."""

from ..counter_snapshot import permanent_counter_snapshot
from ..replacement.immutable import thaw_value
from .effect_shape_walkers import nested_effects


DEPARTURE_COUNTER_COPY_CAPABILITY = "counter.producer.departure_lki_copy"
DEPARTURE_COUNTER_COPY_MECHANIC = "departure-lki-counter-copy"
DEPARTURE_COUNTERS = "departure_counter_copy_snapshot"
DEPARTURE_HAS_COUNTERS = "departure_counter_copy_has_counters"
DEPARTURE_MUTAGEN_CAPABILITY = "token.creation.controlled_departure_lki_plus_counters"
DEPARTURE_MUTAGEN_TEMPLATE = "controlled-creature-departure-counter-mutagen-v1"
DEPARTURE_MUTAGEN_FIELD = "departure_plus_counter_mutagen_version"
DEPARTURE_PLUS_COUNT = "departure_lki_plus_counter_count"
_DEPARTURE_MUTAGEN_DEPENDENCIES = (
    DEPARTURE_MUTAGEN_CAPABILITY, "token.creation.fixed_definition", "token.ability.fixed_mutagen",
    "trigger.event.normalized_zone_change", "trigger.effect.fixed_event", "trigger.placement.apnap",
)
DEPARTURE_COUNTER_COPY_DEPENDENCIES = (
    DEPARTURE_COUNTER_COPY_CAPABILITY,
    "counter.producer.fixed_event_trigger",
    "counter.producer.fixed_multikind_effect",
    "counter.placement.quantity_replacement",
    "trigger.event.normalized_zone_change",
    "trigger.placement.apnap",
)


def departure_counter_copy_condition():
    return {"all": [
        {"field": "types", "op": "contains_any", "value": ["creature"]},
        {"field": "previous_controller", "op": "eq", "value": "$source.controller"},
        {"field": DEPARTURE_HAS_COUNTERS, "op": "eq", "value": True},
    ]}


def other_death_counter_copy_condition():
    return {"all": [
        {"field": "card", "op": "ne", "value": "$source.ref"},
        {"field": "types", "op": "contains_any", "value": ["creature"]},
        {"field": "previous_controller", "op": "eq", "value": "$source.controller"},
        {"field": DEPARTURE_HAS_COUNTERS, "op": "eq", "value": True},
    ]}


def departure_counter_copy_effect():
    return {"op": "place_counter_batch", "card": "$source", DEPARTURE_COUNTERS: "$context." + DEPARTURE_COUNTERS}


def uses_departure_counter_copy(effect):
    return effect.get("op") == "place_counter_batch" and DEPARTURE_COUNTERS in effect


def departure_counter_copy_node_capabilities(*, effects, target_schema, mechanics, cost_schema):
    if (DEPARTURE_COUNTER_COPY_MECHANIC not in mechanics or target_schema is not None
            or cost_schema is not None or len(effects) != 1
            or thaw_value(effects[0]) != departure_counter_copy_effect()):
        return ()
    return DEPARTURE_COUNTER_COPY_DEPENDENCIES


def departure_counter_mutagen_condition():
    return {"all": [
        {"field": "types", "op": "contains_any", "value": ["creature"]},
        {"field": "previous_controller", "op": "eq", "value": "$source.controller"},
        {"field": "counter_names", "op": "contains_any", "value": ["+1/+1"]},
    ]}


def departure_counter_mutagen_effect():
    from ..compiler.token_templates import fixed_token_creation_effect_template

    mutagen = fixed_token_creation_effect_template("Create a Mutagen token.")
    return {**mutagen.effect, DEPARTURE_MUTAGEN_FIELD: 1}


def departure_counter_mutagen_node_capabilities(effects, target_schema, cost_schema):
    if (target_schema is not None or cost_schema is not None or len(effects) != 1
            or type(effects[0].get(DEPARTURE_MUTAGEN_FIELD)) is not int
            or type(effects[0].get("quantity")) is not int
            or thaw_value(effects[0]) != departure_counter_mutagen_effect()):
        return ()
    return _DEPARTURE_MUTAGEN_DEPENDENCIES


def _departure_counter_mutagen_dependencies(program):
    from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE

    required = departure_counter_mutagen_node_capabilities(
        program.effects, program.target_schema, program.cost_schema,
    )
    if (not required or (program.event, program.active_zone) != ("permanent.leave", "battlefield")
            or program.handlers or program.trigger_limit is not None
            or thaw_value(program.event_condition) != departure_counter_mutagen_condition()
            or CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage
            or {"intervening_condition", "one_or_more_event_batch"}.intersection(program.coverage)):
        raise ValueError("Departure Mutagens require the original controlled creature with +1/+1 counters")
    return required


def bind_departure_counter_mutagen(host, item, effect):
    if DEPARTURE_MUTAGEN_FIELD not in effect:
        return effect
    context = item.context
    program = host.semantics.get(item.semantic_key) if item.semantic_key else None
    copied_from = context.get("copied_from_stack")
    count = context.get(DEPARTURE_PLUS_COUNT)
    if (program is None or not host.semantic_program_is_current_trusted(program)
            or not set(_departure_counter_mutagen_dependencies(program)) <= set(program.capability_dependencies)
            or item.kind not in {"triggered_ability", "triggered_ability_copy"}
            or (item.kind == "triggered_ability" and item.controller != context.get("previous_controller"))
            or (item.kind == "triggered_ability_copy" and (
                type(copied_from) is not str or not copied_from or copied_from == item.ref))
            or context.get("event") != "permanent.leave" or context.get("currently_resolving") is not True
            or item.targets or context.get("from") != "battlefield" or "creature" not in context.get("types", ())
            or "+1/+1" not in context.get("counter_names", ()) or type(count) is not int or count < 1
            or type(effect.get(DEPARTURE_MUTAGEN_FIELD)) is not int or type(effect.get("quantity")) is not int
            or effect != departure_counter_mutagen_effect()):
        raise ValueError("Departure Mutagens lost their original resolving creature and +1/+1 counter facts")
    result = {key: value for key, value in effect.items() if key != DEPARTURE_MUTAGEN_FIELD}
    return {**result, "quantity": count}


def departure_counter_copy_program_dependencies(program):
    from .effect_shape_walkers import contains_nested_key

    if (DEPARTURE_MUTAGEN_CAPABILITY in program.capability_dependencies
            or contains_nested_key((program.effects, program.handlers), DEPARTURE_MUTAGEN_FIELD)):
        return _departure_counter_mutagen_dependencies(program)
    effects = tuple(program.effects)
    marked = tuple(effect for effect in nested_effects((*effects, *program.handlers))
                   if uses_departure_counter_copy(effect))
    if not marked:
        if DEPARTURE_COUNTER_COPY_CAPABILITY in program.capability_dependencies:
            raise ValueError("Departure counter copy lost the original bound effect")
        return ()
    if (effects != marked or program.active_zone != "battlefield" or program.handlers or not (
        program.event == "permanent.leave" and thaw_value(program.event_condition) == departure_counter_copy_condition()
        or program.event == "creature.dies" and thaw_value(program.event_condition) == other_death_counter_copy_condition()
    )):
        raise ValueError("A departure counter copy requires the original controlled creature occurrence")
    required = departure_counter_copy_node_capabilities(
        effects=program.effects, target_schema=program.target_schema,
        mechanics=program.coverage, cost_schema=program.cost_schema,
    )
    if not required:
        raise ValueError("A departure counter copy requires one original LKI result")
    return required


def departure_counter_copy_context(host, event, context, occurrence):
    from .event_subscriptions import event_has_capability_subscriber

    if event not in {"permanent.leave", "creature.dies"}:
        return context
    copy_counters = event_has_capability_subscriber(host, event, DEPARTURE_COUNTER_COPY_CAPABILITY)
    count_plus = event == "permanent.leave" and event_has_capability_subscriber(host, event, DEPARTURE_MUTAGEN_CAPABILITY)
    if not copy_counters and not count_plus:
        return context
    snapshot = permanent_counter_snapshot(occurrence.previous_counters or {})
    context = dict(context)
    if copy_counters:
        context.update({DEPARTURE_COUNTERS: dict(snapshot), DEPARTURE_HAS_COUNTERS: bool(snapshot)})
    if count_plus:
        from ..native_rules import native
        native_departure_plus_counter_count = native.native_departure_plus_counter_count

        context[DEPARTURE_PLUS_COUNT] = native_departure_plus_counter_count(dict(snapshot))
    return context


def departure_counter_copy_intent(effect, context):
    from ..semantic_runtime.context import SemanticNodeError
    from ..semantic_runtime.direct_target_fields import validate_direct_target_effect
    from ..semantic_runtime.intents import CounterPlacementAmount, PlaceCounterBatchIntent

    fields = validate_direct_target_effect(
        effect, context, operation="place_counter_batch", reference_field="card",
        family_label="Copy departure counters", allow_replacement_selections=True,
        additional_allowed_fields=(DEPARTURE_COUNTERS,),
    )
    source = context.source
    if source is None or source.logical_object_id is None or source.card_ref != fields.object_ref:
        return None
    try:
        snapshot = permanent_counter_snapshot(effect[DEPARTURE_COUNTERS])
        return PlaceCounterBatchIntent(
            actor=context.actor, object_ref=fields.object_ref, reason=fields.reason,
            source_ref=source.stack_ref, replacement_selections=fields.replacement_selections,
            recipient_identity=source.logical_object_id, source_departure=True,
            placements=tuple(CounterPlacementAmount(name, amount) for name, amount in snapshot.items()),
        )
    except (TypeError, ValueError) as exc:
        raise SemanticNodeError(str(exc)) from exc
