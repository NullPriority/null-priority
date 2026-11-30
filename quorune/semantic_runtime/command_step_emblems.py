"""Closed static command-emblem participants for actual untap and draw steps."""

from dataclasses import dataclass

from ..drawing.model import QueuedDraw
from ..object_predicate import ObjectQuerySpec
from ..replacement.immutable import FrozenMap
from .context import SemanticNodeError


DRAW_EVENT = "draw.step"
UNTAP_EVENT = "untap.step"
DRAW_HANDLER_ID = "participation.draw-step.command-emblem.v1"
DRAW_CAPABILITY = "draw.step.command_emblem_participation"
UNTAP_CAPABILITY = "untap.step.command_emblem_participation"
DRAW_TEMPLATE = "command-emblem-opponent-draw-step-v1"
UNTAP_TEMPLATE = "command-emblem-opponent-untap-step-v1"
COMMAND_STEP_CAPABILITIES = {DRAW_EVENT: DRAW_CAPABILITY, UNTAP_EVENT: UNTAP_CAPABILITY}


def command_emblem_draw_descriptor():
    return {"handler_id": DRAW_HANDLER_ID, "schema_version": 1, "event": DRAW_EVENT,
            "turn_relation": "opponent", "count": 1}


def command_emblem_untap_descriptor():
    return {
        "handler_id": "participation.untap-step.static.v1", "schema_version": 1, "event": UNTAP_EVENT,
        "condition": {"turn_relation": "other_player", "source_state": "any"},
        "subject": {"relation": "query", "controller_relation": "source_controller",
                    "predicate": ObjectQuerySpec(zones=("battlefield",)).canonical_dict()},
        "instruction": {"kind": "additional", "maximum": None},
    }


@dataclass(frozen=True, slots=True)
class CommandEmblemDrawHandler:
    handler_id: str = DRAW_HANDLER_ID
    schema_version: int = 1
    family: str = "participation.draw_step.command_emblem"
    event: str = DRAW_EVENT
    rule_references: tuple[str, ...] = ("101.4", "121.2c", "504.1", "504.2")
    capability_dependencies: tuple[str, ...] = (DRAW_CAPABILITY,)

    def validate(self, descriptor) -> int:
        if (FrozenMap(descriptor) != FrozenMap(command_emblem_draw_descriptor())
                or type(descriptor["schema_version"]) is not int or type(descriptor["count"]) is not int):
            raise SemanticNodeError("Command emblem draw requires its exact one-card opponent-step instruction")
        return descriptor["count"]

    def lower(self, descriptor, context):
        count = self.validate(descriptor)
        return (QueuedDraw(context.source_controller, count, "opponent draw step emblem"),)


def command_step_program_dependencies(program):
    capability = COMMAND_STEP_CAPABILITIES.get(program.event)
    claimed = set(COMMAND_STEP_CAPABILITIES.values()).intersection(program.capability_dependencies)
    template = program.provenance.get("template_id")
    if not (program.event == DRAW_EVENT or template in {DRAW_TEMPLATE, UNTAP_TEMPLATE}
            or program.event == UNTAP_EVENT and (claimed or program.active_zone == "command")
            or program.active_zone == "command" and claimed):
        return ()
    from ..emblem_program_model import EMBLEM_CHILD_COVERAGE

    expected = {DRAW_EVENT: (DRAW_TEMPLATE, command_emblem_draw_descriptor),
                UNTAP_EVENT: (UNTAP_TEMPLATE, command_emblem_untap_descriptor)}
    if (capability is None or program.active_zone != "command" or program.effects
            or program.target_schema is not None or program.event_condition is not None
            or program.cost_schema is not None or program.trigger_limit is not None or len(program.handlers) != 1
            or program.provenance.get("granted_only") is not True or EMBLEM_CHILD_COVERAGE not in program.coverage):
        raise ValueError("Turn-step emblem participation requires its exact command-zone source")
    template, descriptor = expected[program.event]
    handler, = program.handlers
    if (program.provenance.get("template_id") != template or type(handler.get("schema_version")) is not int
            or FrozenMap(handler) != FrozenMap(descriptor())):
        raise ValueError("Turn-step emblem changed its static participant")
    if program.event == DRAW_EVENT:
        CommandEmblemDrawHandler().validate(handler)
        return (capability, "zone.draw.library_to_hand")
    return (capability, "untap.step.static_participation")


def command_step_programs(host, event):
    from ..emblem_programs import command_emblem_programs

    if not any(program.active_zone == "command" for program in host.semantics.programs_for_event(event)):
        return
    for source in host._semantic_event_sources(zones={"command"}):
        if source.object_kind != "emblem" or source.controller not in host.active_seats:
            continue
        for program in command_emblem_programs(host.semantics, source, program_is_trusted=host.semantic_program_is_current_trusted):
            if program.event == event and command_step_program_dependencies(program):
                yield source, program


def command_draw_step_participants(host, active):
    from .untap_steps import UntapStepSourceContext, default_untap_step_component_registry

    participants = [(source, program) for source, program in command_step_programs(host, DRAW_EVENT)
                    if source.controller != active]
    if not participants:
        return ()
    apnap = {seat: index for index, seat in enumerate(host.apnap_order())}
    participants.sort(key=lambda pair: (apnap[pair[0].controller], pair[0].ref, pair[1].key))
    registry = default_untap_step_component_registry()
    return tuple(draw for source, program in participants for draw in registry.lower(
        program.handlers[0],
        UntapStepSourceContext(source.object_id, source.ref, source.controller, False, program.key),
    ))
