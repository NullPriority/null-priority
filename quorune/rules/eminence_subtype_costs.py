"""Typed command-or-battlefield Eminence discounts and their shared host read."""
from dataclasses import dataclass

from _quorune_rules_native import native_eminence_other_subtype_applies, native_eminence_subtype_descriptor

from ..ability_fragments import StaticComponentSpec
from ..cast_cost_modifiers import CastCostAffectedController, PublicCastCostModifierSpec
from ..object_predicate import ObjectQuerySpec
from ..semantic_runtime.context import SemanticNodeError

CAPABILITY = 'casting.cost.command_or_battlefield_other_subtype_reduction'
EVENT = 'cast.cost.modify'


@dataclass(frozen=True, slots=True)
class EminenceSubtypeCostHandler:
    subtype: str
    schema_version: int = 1
    family: str = 'casting.cost.command_or_battlefield_other_subtype'
    event: str = EVENT
    rule_references: tuple[str, ...] = ('601.2f', '601.2g', '611.3a', '702.129')
    capability_dependencies: tuple[str, ...] = (CAPABILITY,)

    @property
    def handler_id(self):
        return f'modification.cast-cost.command-or-battlefield-{self.subtype}.v1'

    @property
    def template(self):
        return f'command-or-battlefield-other-{self.subtype}-cost-v1'

    def descriptor(self):
        return {'handler_id': self.handler_id, 'schema_version': 1, 'event': EVENT,
                'subtype': self.subtype, 'amount': 1}

    def validate(self, value):
        if not native_eminence_subtype_descriptor(value, self.handler_id, self.subtype):
            raise SemanticNodeError('Eminence requires its exact typed subtype and discount')
        return PublicCastCostModifierSpec(
            CastCostAffectedController.SOURCE_CONTROLLER,
            (ObjectQuerySpec(subtypes_any=(self.subtype,)),),
            -1,
        )

    def lower(self, value, context):
        return (self.validate(value),)


HANDLERS = {handler.handler_id: handler for handler in (
    EminenceSubtypeCostHandler('sphinx'), EminenceSubtypeCostHandler('dragon'),
)}


def compiler_component(text, *, card_name):
    from .eminence_dragon_cost import compiler_component as dragon
    from .eminence_sphinx_cost import compiler_component as sphinx

    return sphinx(text, card_name=card_name) or dragon(text, card_name=card_name)


def runtime_dependencies(program):
    markers = tuple(value for value in program.handlers if value.get('handler_id') in HANDLERS)
    template = getattr(program, 'provenance', {}).get('template_id')
    known_template = any(template == handler.template for handler in HANDLERS.values())
    if not markers and not known_template and CAPABILITY not in program.capability_dependencies:
        return ()
    if (len(markers) != 1 or (program.event, program.active_zone) != (EVENT, 'all')
            or len(program.handlers) != 1 or program.effects or program.event_condition is not None
            or program.target_schema is not None or program.cost_schema is not None):
        raise ValueError('Eminence subtype reduction requires its exact command-or-battlefield static component')
    marker, = markers
    HANDLERS[marker['handler_id']].validate(marker)
    return (CAPABILITY,)


def active_reductions(host, seat, card, row, *, face_down_method):
    if seat not in host.active_seats or face_down_method is not None:
        return ()
    subtypes = list(row.subtypes)
    if not {subtype.casefold() for subtype in subtypes}.intersection(('sphinx', 'dragon')):
        return ()
    found = []
    for zone in ('command', 'battlefield'):
        for object_id in host.state.players[seat].zones[zone]:
            source = host.state.cards[object_id]
            if source.zone != zone or source.controller != seat or source.phased_out:
                continue
            if zone == 'battlefield':
                programs = (host.semantics.get(fragment.semantic_key)
                            for fragment in host._effective_ability_fragments(source)
                            if isinstance(fragment, StaticComponentSpec))
            else:
                programs = host.semantics.runtime_handler_programs_for_oracle(
                    source.oracle_id, active_zone='all', event=EVENT,
                )
            for program in programs:
                if program is None or not host.semantic_program_is_current_trusted(program):
                    continue
                for marker in program.handlers:
                    handler = HANDLERS.get(marker.get('handler_id'))
                    if handler is None or not native_eminence_other_subtype_applies(
                        source.object_id, card.object_id, subtypes, handler.subtype, False,
                    ):
                        continue
                    try:
                        required = runtime_dependencies(program)
                    except (TypeError, ValueError, KeyError):
                        continue
                    if set(required) <= set(program.capability_dependencies):
                        found.append(handler.validate(marker))
    return tuple(found)
