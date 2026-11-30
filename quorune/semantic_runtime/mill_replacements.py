from __future__ import annotations

"""Current static sources and typed quantity replacement for a Mill instruction."""

from collections.abc import Mapping
from dataclasses import dataclass
from functools import lru_cache

from ..ability_fragments import static_component_keys
from ..replacement import AddAmount, MultiplyAmount, ReplacementClass, ReplacementEffect
from .component_registry import RuntimeComponentRegistry
from .context import SemanticNodeError
from .current_ability_components import program_has_current_ability_fragments


MILL_AMOUNT_EVENT = "mill.amount"
MILL_AMOUNT_HANDLER = "replacement.mill.amount.v1"
MILL_AMOUNT_CAPABILITY = "zone.mill.amount_replacement"


def mill_amount_descriptor(operation):
    return {"handler_id": MILL_AMOUNT_HANDLER, "schema_version": 1,
            "event": MILL_AMOUNT_EVENT, "operation": operation}


@dataclass(frozen=True, slots=True)
class MillAmountSource:
    ref: str
    controller: str
    component: str


@dataclass(frozen=True, slots=True)
class MillAmountHandler:
    handler_id: str = MILL_AMOUNT_HANDLER
    schema_version: int = 1
    family: str = MILL_AMOUNT_HANDLER
    event: str = MILL_AMOUNT_EVENT
    rule_references: tuple[str, ...] = ("614.1a", "614.5", "616.1", "701.17a", "701.17b")
    capability_dependencies: tuple[str, ...] = (MILL_AMOUNT_CAPABILITY,)

    def validate(self, descriptor):
        if (not isinstance(descriptor, Mapping)
                or type(descriptor.get("schema_version")) is not int
                or descriptor.get("operation") not in ("add_four", "double")
                or dict(descriptor) != mill_amount_descriptor(descriptor["operation"])):
            raise SemanticNodeError("Mill amount replacement requires a closed positive operation")

    def lower(self, descriptor, context):
        self.validate(descriptor)
        if not isinstance(context, MillAmountSource):
            raise SemanticNodeError("Mill amount replacement requires a current typed source")
        additive = descriptor["operation"] == "add_four"
        return (ReplacementEffect(
            effect_id=f"{MILL_AMOUNT_HANDLER}:{context.ref}:{context.component}",
            source_id=context.ref, event_kind=MILL_AMOUNT_EVENT, replacement_class=ReplacementClass.OTHER,
            conditions={"affected_player": {"not_in": [context.controller, None]}, "count": {"gt": 0}},
            operations=(AddAmount("count", 4) if additive else MultiplyAmount("count", 2),),
            label=("Mill four additional cards" if additive else "Mill twice as many cards")
                  + f" ({context.ref})",
        ),)


@lru_cache(maxsize=1)
def default_mill_amount_replacement_registry():
    return RuntimeComponentRegistry((MillAmountHandler(),)).freeze()


def collect_mill_amount_replacements(host, players):
    semantics = getattr(host, "semantics", None)
    if semantics is None or not semantics.programs_for_event(MILL_AMOUNT_EVENT):
        return ()
    registry = default_mill_amount_replacement_registry()
    effects = []
    for source in host._semantic_event_sources(zones={"battlefield"}):
        if (source.zone != "battlefield" or source.phased_out or source.controller not in host.active_seats
                or all(player == source.controller for player in players)):
            continue
        data = host._effective_card_data(source)
        for key in static_component_keys(data.get("ability_fragments", ())):
            program = semantics.get(key)
            if (program is None or program.event != MILL_AMOUNT_EVENT or program.active_zone != "battlefield"
                    or not host.semantic_program_is_current_trusted(program)
                    or not program_has_current_ability_fragments(program, data)):
                continue
            for index, descriptor in enumerate(program.handlers):
                effects.extend(registry.lower(
                    descriptor, MillAmountSource(source.ref, source.controller, f"{key}:{index}"),
                ))
    return tuple(effects)
