"""Reconcile admitted copy-cost components with their ordered printed declarations."""
from collections.abc import Callable, Iterable
from typing import TypeVar

from ...casualty_model import FixedCasualtySpec
from ...replicate_model import FixedManaReplicateSpec

_Spec = TypeVar('_Spec', FixedCasualtySpec, FixedManaReplicateSpec)


def printed_copy_costs(host, card, handler_id: str, printed: Callable[..., Iterable[_Spec]],
                       registry, admitted) -> tuple[_Spec, ...]:
    record = host.card_record(card)
    if (record is None or record.layout != 'normal' or record.faces
            or card.annotations.get('copy_overrides') is not None):
        return ()
    if getattr(card, 'oracle_id', record.oracle_id) != record.oracle_id:
        raise ValueError('Copy cost source changed its printed identity')
    found = {}
    programs = host.semantics.runtime_handler_programs_for_oracle(
        record.oracle_id, active_zone='all', event='cast.cost')
    for program in programs:
        descriptors = [row for row in program.handlers if row.get('handler_id') == handler_id]
        if not descriptors:
            continue
        if (getattr(program, 'oracle_id', record.oracle_id) != record.oracle_id
                or not host.semantic_program_is_current_trusted(program) or not admitted(program)):
            raise ValueError(f'Foreign or untrusted {handler_id} declaration')
        for descriptor in descriptors:
            spec, = registry.lower(descriptor, None)
            if spec.instance_id in found:
                raise ValueError(f'Duplicate {handler_id} declaration')
            found[spec.instance_id] = spec
    if not found:
        return ()
    expected = tuple(printed(record))
    if len(expected) != len(found) or any(found.get(s.instance_id) != s for s in expected):
        raise ValueError(f'Incomplete or stale printed {handler_id} declarations')
    return expected
