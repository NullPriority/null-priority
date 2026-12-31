from __future__ import annotations

"""Read-only validation and source binding for compiled command-zone emblems."""

from .emblem_program_model import (
    CompiledEmblemSpec, EMBLEM_CHILD_COVERAGE, EMBLEM_PROGRAM_ANNOTATION,
)
from .errors import GameRuleError


def _valid_emblem_cost(reference, program):
    if reference.kind != 'activated':
        return program.cost_schema is None
    from .rules.sacrifice_power_emblem import is_closed

    return is_closed(program)


def resolve_emblem_programs(semantics, spec, *, program_is_trusted):
    if not isinstance(spec, CompiledEmblemSpec):
        raise GameRuleError('Emblem abilities require a closed compiled specification')
    result = []
    for reference in spec.abilities:
        program = semantics.get(reference.semantic_key)
        if (program is None or program.key != reference.semantic_key or program.oracle_id != spec.oracle_id
                or program.active_zone != 'command' or program.event != reference.event
                or program.provenance.get('granted_only') is not True
                or EMBLEM_CHILD_COVERAGE not in program.coverage
                or not _valid_emblem_cost(reference, program)
                or tuple(sorted(program.capability_dependencies)) != reference.capabilities
                or (reference.kind == 'static' and (program.effects or not program.handlers))
                or (reference.kind == 'triggered' and not program.effects)
                or not program_is_trusted(program)):
            raise GameRuleError('An emblem ability references an unavailable or different trusted command program')
        result.append(program)
    return tuple(result)


def command_emblem_programs(semantics, source, *, program_is_trusted):
    raw = source.annotations.get(EMBLEM_PROGRAM_ANNOTATION)
    if raw is None:
        return ()
    if (source.object_kind != 'emblem' or source.zone != 'command'
            or source.owner != source.controller or source.phased_out):
        raise GameRuleError('Compiled emblem programs require their owned command-zone source')
    try:
        spec = CompiledEmblemSpec.from_dict(raw)
    except (TypeError, ValueError) as exc:
        raise GameRuleError(str(exc)) from exc
    return resolve_emblem_programs(semantics, spec, program_is_trusted=program_is_trusted)
