from __future__ import annotations

"""One scoped current-controller reduction of the generic Plot price."""

from dataclasses import dataclass
from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..card_programs.admission import REQUIRES_COMPLETE_CARD_PROGRAM_FIELD
from ..native_rules import native
from ..semantic_runtime.context import SemanticNodeError


CAPABILITY = "cost.modification.controller_plot_generic"
HANDLER = "cost.plot.controller_generic.v1"
EVENT = "cast.cost.modify"
TEMPLATE = "fixed-controller-plot-special-action-discount-v1"


def compiled_plot_cost_reduction(text):
    generic = native.parse_plot_cost_reduction(text)
    if generic is None:
        return None
    return TEMPLATE, {
        "handler_id": HANDLER, "schema_version": 1, "event": EVENT, "generic": generic,
        REQUIRES_COMPLETE_CARD_PROGRAM_FIELD: True,
    }, CAPABILITY


@dataclass(frozen=True, slots=True)
class PlotCostReduction:
    generic: int


@dataclass(frozen=True, slots=True)
class ControllerPlotCostReductionHandler:
    handler_id: str = HANDLER
    schema_version: int = 1
    family: str = CAPABILITY
    event: str = EVENT
    rule_references: tuple[str, ...] = ("116.2k", "118.7a", "702.170a")
    capability_dependencies: tuple[str, ...] = (CAPABILITY,)

    def validate(self, descriptor):
        try:
            return PlotCostReduction(native.plot_cost_reduction_descriptor(
                descriptor, self.handler_id, self.event, REQUIRES_COMPLETE_CARD_PROGRAM_FIELD,
            ))
        except (TypeError, ValueError) as exc:
            raise SemanticNodeError(str(exc)) from exc

    def lower(self, descriptor, context):
        return (self.validate(descriptor),)


def plot_cost_reduction_program_dependencies(program):
    marked = tuple(row for row in program.handlers if row.get("handler_id") == HANDLER)
    if not marked and CAPABILITY not in program.capability_dependencies:
        return ()
    if ((program.event, program.active_zone) != (EVENT, "battlefield")
            or len(marked) != 1 or tuple(program.handlers) != marked or program.effects
            or program.cost_schema is not None or program.target_schema is not None
            or program.event_condition is not None
            or not {"static_ability", CURRENT_ABILITY_FRAGMENT_COVERAGE} <= set(program.coverage)):
        raise ValueError("Plot reduction must come from the original current battlefield static ability")
    ControllerPlotCostReductionHandler().validate(marked[0])
    return (CAPABILITY,)


def discounted_plot_requirements(host, seat, requirements):
    semantics = getattr(host, "semantics", None)
    if semantics is None or not any(CAPABILITY in program.capability_dependencies
                                   for program in semantics.programs_for_event(EVENT)):
        return requirements
    from ..semantic_runtime.cast_costs import _current_public_cost_programs, default_cast_cost_component_registry

    registry = default_cast_cost_component_registry()
    grants = [
        spec.generic
        for source, program in _current_public_cost_programs(host)
        if source.controller == seat and CAPABILITY in program.capability_dependencies
        for descriptor in program.handlers
        if descriptor.get("handler_id") == HANDLER
        for spec in registry.lower(descriptor, source)
    ]
    return {**requirements, "GENERIC": native.reduce_plot_generic_requirement(requirements["GENERIC"], grants)}
