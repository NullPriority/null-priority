"""The exact optional tap and follow-up of the original battlefield entrant."""

from ..replacement.immutable import FrozenMap
from .entry_type_return import battlefield_entry_observation

OPERATION = "optional_entry_tap_proliferate"
CAPABILITY = "resolution.choice.optional_entry_tap_proliferate"
INSTRUCTION = FrozenMap({
    "op": OPERATION, "version": 1, "player": "$controller",
    "card": "$context.card", "incarnation": "$context.card_object_identity",
})


def entry_tap_proliferate_capabilities(*, effects, target_schema, cost_schema=None, **_):
    if target_schema is None and cost_schema is None and len(effects) == 1:
        (effect,) = effects
        if type(effect.get("version")) is int and FrozenMap(effect) == INSTRUCTION:
            return (CAPABILITY, "permanent.tap.effect", "counter.producer.proliferate")
    return ()


def require_entry_tap_proliferate(host, item, effect, *, resuming_actor=None):
    if effect.get("op") != OPERATION:
        return
    program = host.semantics.get(item.semantic_key)
    if (item.kind != "triggered_ability" or item.targets or item.context.get("currently_resolving") is not True
            or resuming_actor is not None and resuming_actor != item.controller
            or program is None or not host.semantic_program_is_current_trusted(program)
            or (program.event, program.active_zone) != ("permanent.enter.self", "battlefield")
            or program.handlers or program.event_condition is not None or program.trigger_limit is not None
            or CAPABILITY not in program.capability_dependencies
            or not entry_tap_proliferate_capabilities(effects=program.effects, target_schema=program.target_schema,
                                                      cost_schema=program.cost_schema)):
        raise ValueError("Optional self tap requires its original registered entry trigger")
    observation = battlefield_entry_observation(item.context.get("event"), item.context)
    if observation.identity.object_id != item.source_object_id:
        raise ValueError("Optional self tap requires its own entrant")
    if FrozenMap(effect) != FrozenMap(host._semantic_value(program.effects[0], item)):
        raise ValueError("Optional self tap changed its entrant or follow-up")


def eligible_entry_tap(effect, query):
    row = query.object(effect["card"], zones=("battlefield",))
    return (row is not None and not row.tapped and not row.phased_out
            and row.logical_object_id == effect["incarnation"])
