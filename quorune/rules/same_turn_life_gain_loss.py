"""Watch a controller's committed life gains for the rest of this turn."""

from ..life_gain_watcher_model import EVENT, FIELD, LABEL, validate_watcher
from ..replacement.immutable import FrozenMap


CAPABILITY = "trigger.delayed.same_turn_life_gain_opponent_loss"
TEMPLATE = "same-turn-life-gain-opponent-loss-v1"
DEPENDENCIES = (
    CAPABILITY, "trigger.event.normalized_life_gain", "trigger.placement.apnap", "life.change.effect",
)


def effect(controller="$controller"):
    return {"op": "delayed_trigger", "controller": controller, FIELD: 1}


def template(text):
    from ..native_rules import native

    if native.native_same_turn_life_gain_loss_text(" ".join(text.split())):
        return TEMPLATE, (effect(),), None, ("cr-119-life", "cr-603-handling-triggered-abilities")
    return None


def node_dependencies(*, effects, target_schema, **kwargs):
    if (target_schema is None and len(effects) == 1 and type(effects[0].get(FIELD)) is int
            and FrozenMap(effects[0]) == FrozenMap(effect())):
        return DEPENDENCIES
    return ()


def runtime_dependencies(program):
    from .effect_shape_walkers import contains_nested_key

    if (CAPABILITY not in program.capability_dependencies
            and program.provenance.get("template_id") != TEMPLATE
            and not contains_nested_key((program.effects, program.handlers), FIELD)):
        return ()
    required = node_dependencies(effects=program.effects, target_schema=program.target_schema)
    if (not required or (program.event, program.active_zone) != ("activate", "battlefield")
            or len(program.handlers) != 1 or program.event_condition is not None
            or contains_nested_key(program.handlers, FIELD)):
        raise ValueError("Life-gain watch requires one exact original battlefield activation")
    return required


def is_closed(program):
    try:
        required = runtime_dependencies(program)
    except (TypeError, ValueError):
        return False
    return bool(required) and set(required).issubset(program.capability_dependencies)


def schedule_life_gain_loss(host, resolved, *, actor):
    from ..continuous_effect_state import ResolutionEffectSource
    from ..trigger_processing import schedule_delayed_trigger

    if (type(resolved.get(FIELD)) is not int
            or FrozenMap({key: value for key, value in resolved.items() if key != "_runtime_source"})
            != FrozenMap(effect(actor))):
        raise ValueError("Life-gain watch lost its exact resolved duration")
    source = ResolutionEffectSource.from_effect(resolved)
    item = next((item for item in host.state.stack if item.ref == source.stack_ref), None)
    if (item is None or item.kind not in {"activated_ability", "activated_ability_copy"}
            or item.controller != actor or item.context.get("currently_resolving") is not True):
        raise ValueError("Life-gain watch requires the current resolving activation")
    program = host.semantics.get(item.semantic_key) if item.semantic_key else None
    if program is None or not host.semantic_program_is_current_trusted(program) or not is_closed(program):
        raise ValueError("Life-gain watch requires its exact trusted activated program")
    return schedule_delayed_trigger(
        host, controller=actor, label=LABEL, event_kind=EVENT, condition={FIELD: 1},
        stack_template={}, once=False, expires_turn_sequence=host.state.turn_sequence,
    ).ref


def life_gain_matches(trigger, context):
    from ..native_rules import native

    validate_watcher(trigger)
    return native.native_life_gain_loss_matches(context, trigger.controller)


def life_gain_loss_context(state, trigger, context):
    if (not trigger.active or trigger.expires_turn_sequence != state.turn_sequence
            or context is None or not life_gain_matches(trigger, context)):
        raise ValueError("Life-gain watch result requires its original committed life gain")
    return {"dynamic_effects": [{"op": "lose_life_each_opponent", "amount": context["amount"]}]}


def collect_life_gain_loss(host, event, pending):
    triggers = getattr(host.state, "delayed_triggers", ())
    if not triggers:
        return

    from ..trigger_processing import TriggerProcessingOwner

    context = event.semantic_context()
    owner = TriggerProcessingOwner(host)
    for trigger in triggers:
        if FIELD in trigger.condition and owner.trigger_matches(trigger, EVENT, context):
            pending.append(owner.materialize_delayed_trigger(trigger, event_context=context))
