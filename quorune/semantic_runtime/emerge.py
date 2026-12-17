from __future__ import annotations

"""Pure fixed Emerge cost component for the existing cost registry."""

from collections.abc import Mapping
from dataclasses import dataclass
from ..card_programs.admission import REQUIRES_COMPLETE_CARD_PROGRAM_FIELD
from ..emerge_model import EMERGE_CAPABILITY, EMERGE_HANDLER, EMERGE_TEMPLATE_PREFIX, FixedManaEmergeSpec
from .component_registry import exact_fields
from .context import SemanticNodeError


@dataclass(frozen=True, slots=True)
class FixedManaEmergeHandler:
    handler_id: str = EMERGE_HANDLER
    schema_version: int = 1
    family: str = EMERGE_CAPABILITY
    event: str = 'cast.cost'
    rule_references: tuple[str, ...] = ('601.2b', '601.2f', '601.2h', '702.119a', '702.119b', '702.119c')
    capability_dependencies: tuple[str, ...] = (EMERGE_CAPABILITY,)

    def validate(self, descriptor):
        exact_fields(descriptor, {'handler_id', 'schema_version', 'event',
            REQUIRES_COMPLETE_CARD_PROGRAM_FIELD, 'emerge'}, field='fixed Emerge cost')
        if (descriptor['handler_id'] != self.handler_id or type(descriptor['schema_version']) is not int
                or descriptor['schema_version'] != 1 or descriptor['event'] != self.event
                or descriptor[REQUIRES_COMPLETE_CARD_PROGRAM_FIELD] is not True):
            raise SemanticNodeError('Emerge cost identity changed')
        try:
            return FixedManaEmergeSpec.from_dict(descriptor['emerge'])
        except (TypeError, ValueError) as exc:
            raise SemanticNodeError(str(exc)) from exc

    def lower(self, descriptor, context):
        return (self.validate(descriptor),)


def emerge_program_spec(program) -> FixedManaEmergeSpec | None:
    """Interpret the component, never the program's claimed dependencies or trust."""
    template = program.provenance.get('template_id')
    marked = ('fixed_mana_emerge' in program.coverage
        or isinstance(template, str) and template.startswith(EMERGE_TEMPLATE_PREFIX))
    descriptors = [row for row in program.handlers
        if isinstance(row, Mapping) and row.get('handler_id') == EMERGE_HANDLER]
    if not descriptors and not marked:
        return None
    if (len(descriptors) != 1 or len(program.handlers) != 1
            or (program.event, program.active_zone) != ('cast.cost', 'all')
            or program.effects or program.target_schema is not None or program.cost_schema is not None
            or program.event_condition is not None or program.trigger_limit is not None):
        raise SemanticNodeError('Emerge needs one unconditional standalone cost component')
    # Imported lazily because the cost registry itself registers this handler.
    from .cast_costs import default_cast_cost_component_registry

    spec, = default_cast_cost_component_registry().lower(descriptors[0], None)
    if not isinstance(spec, FixedManaEmergeSpec) or template != spec.template_id:
        raise SemanticNodeError('Emerge template does not match its cost declaration')
    return spec
