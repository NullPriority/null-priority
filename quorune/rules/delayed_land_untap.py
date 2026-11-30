"""One private draw followed by a source-bound next-end-step land choice."""

from collections.abc import Mapping

from ..replacement.immutable import thaw_value
from ..target_source import TARGETING_SOURCE_CONTEXT, TargetingSourceBinding
from ..untargeted_untap_model import FixedLandUntapChoiceSpec, UNTARGETED_UNTAP_CAPABILITY


CAPABILITY = "trigger.delayed.fixed_land_untap"
MECHANIC = "draw-then-next-end-step-land-untap"
TEMPLATE = "draw-then-next-end-step-land-untap-v1"
FIELD = "next_end_step_land_untap_version"
DEPENDENCIES = (
    CAPABILITY, "zone.draw.library_to_hand", "trigger.placement.apnap",
    UNTARGETED_UNTAP_CAPABILITY, "permanent.untap.effect",
)
LABEL = "Untap up to two lands"


def _delayed_stack():
    return {"label": LABEL, "context": {"dynamic_effects": [FixedLandUntapChoiceSpec(2).effect()]}}


def _delayed_instruction():
    return {
        "op": "delayed_trigger", FIELD: 1, "controller": "$controller",
        "label": LABEL, "event": "step.begin",
        "condition": {"phase": "ending", "step": "end_step"},
        "source_binding": f"$context.{TARGETING_SOURCE_CONTEXT}",
        "once": True, "stack": _delayed_stack(),
    }


def draw_and_schedule_land_untap():
    return (
        {"op": "draw", "player": "$controller", "count": 1, "private": True},
        _delayed_instruction(),
    )


def validate_next_end_step_land_untap(effect, *, actor=None):
    actual = thaw_value(effect)
    expected = _delayed_instruction()
    if not isinstance(actual, Mapping) or type(actual.get(FIELD)) is not int or actual.get("once") is not True:
        raise ValueError("Delayed land untap requires one exact scheduled instruction")
    if actor is not None:
        actual.pop("_runtime_source", None)
        actual.pop("reason", None)
        source = TargetingSourceBinding.from_dict(actual.get("source_binding"))
        if source.zone != "battlefield":
            raise ValueError("Delayed land untap requires its original battlefield source")
        expected.update(controller=actor, source_binding=source.to_dict())
        expected["stack"]["context"]["dynamic_effects"][0]["player"] = actor
    if actual != expected:
        raise ValueError("Delayed land untap changed its timing, source, or land choice")


def delayed_land_untap_node_dependencies(effects, *, target_schema, cost_schema, active_zone, mechanics):
    if (MECHANIC not in mechanics or target_schema is not None or active_zone != "battlefield"
            or type((cost_schema or {}).get("loyalty_delta")) is not int or len(effects) != 2):
        return ()
    draw, delayed = effects
    expected_draw, _ = draw_and_schedule_land_untap()
    if (not isinstance(draw, Mapping) or type(draw.get("count")) is not int
            or draw.get("private") is not True or thaw_value(draw) != expected_draw):
        return ()
    try:
        validate_next_end_step_land_untap(delayed)
    except (TypeError, ValueError):
        return ()
    return DEPENDENCIES


def delayed_land_untap_runtime_dependencies(program):
    from .effect_shape_walkers import nested_effects

    if (CAPABILITY not in program.capability_dependencies and MECHANIC not in program.coverage
            and not any(FIELD in effect for effect in nested_effects((program.effects, program.handlers)))):
        return ()
    required = delayed_land_untap_node_dependencies(
        program.effects, target_schema=program.target_schema, cost_schema=program.cost_schema,
        active_zone=program.active_zone, mechanics=program.coverage,
    )
    if (not required or program.event != "activate" or program.event_condition is not None
            or program.trigger_limit is not None or program.provenance.get("template_id") != TEMPLATE
            or tuple(handler.get("handler_id") for handler in program.handlers) != ("activation.catalog.pinned.v1",)):
        raise ValueError("Delayed land untap requires the complete draw and loyalty activation")
    return required


def is_closed_delayed_land_untap_program(program):
    try:
        required = delayed_land_untap_runtime_dependencies(program)
    except ValueError:
        return False
    return bool(required) and set(required) <= set(program.capability_dependencies)


def bind_next_end_step_land_untap(effect, *, actor):
    validate_next_end_step_land_untap(effect, actor=actor)
    # The future ability resolves for its own controller, including a stack copy.
    return {**effect, "stack": _delayed_stack()}
