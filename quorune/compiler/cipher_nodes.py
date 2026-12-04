"""Compose Cipher after a complete ordinary spell body and declare its exile grant."""
from collections.abc import Mapping
from dataclasses import dataclass, replace
from ..cipher_model import CIPHER_CAPABILITY, CIPHER_ENCODE_OPERATION, CIPHER_GRANT_HANDLER, CIPHER_HANDLER
from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleNode, append_residual


@dataclass(frozen=True, slots=True)
class CipherCompilationContext:
    row: tuple
    row_index: int


CIPHER_RESOLUTION_COVERAGE = "cipher_spell_resolution"
_CIPHER_RESOLUTION = {"op": CIPHER_ENCODE_OPERATION}
_CIPHER_DESCRIPTOR = {"handler_id": CIPHER_HANDLER, "schema_version": 1, "event": "resolve"}


def composed_spell_handlers_are_closed(nodes):
    if not any(node.handlers for node in nodes):
        return True
    last = nodes[-1]
    return (
        all(not node.handlers for node in nodes[:-1])
        and last.handlers == (_CIPHER_DESCRIPTOR,)
        and CIPHER_RESOLUTION_COVERAGE in last.runtime_coverage
        and bool(last.effects) and last.effects[-1] == _CIPHER_RESOLUTION
    )


def cipher_ordinary_body(program):
    if (CIPHER_CAPABILITY not in program.capability_dependencies
            or len(program.effects) < 2 or program.effects[-1] != _CIPHER_RESOLUTION):
        return None
    provenance = program.provenance
    components = provenance.get("components")
    if components is not None:
        if not isinstance(components, list) or not components or not isinstance(components[-1], Mapping):
            return None
        last = components[-1]
        count, coverage = last.get("effect_count"), last.get("coverage")
        if (type(count) is not int or count < 2 or not isinstance(coverage, list)
                or CIPHER_RESOLUTION_COVERAGE not in coverage):
            return None
        body_component = {**last, "effect_count": count - 1,
                          "coverage": [value for value in coverage if value != CIPHER_RESOLUTION_COVERAGE]}
        provenance = {**provenance, "components": [*components[:-1], body_component]}
    return replace(
        program, effects=list(program.effects[:-1]), provenance=provenance,
        handlers=[handler for handler in program.handlers if handler.get("handler_id") != CIPHER_HANDLER],
        coverage=[value for value in program.coverage if value != CIPHER_RESOLUTION_COVERAGE],
    )


def cipher_source_rows(record, rows):
    indices = [i for i, (_line, material, _span) in enumerate(rows) if material.casefold() == 'cipher']
    if not indices or len(indices) != 1 or indices[0] != len(rows) - 1:
        return rows, None
    index = indices[0]
    return tuple(row for i, row in enumerate(rows) if i != index), CipherCompilationContext(rows[index], index)


def apply_cipher_context(face, context, *, capability_registry, capability_profile):
    if context is None:
        return face
    nodes = list(face.nodes)
    residuals = list(face.residuals)
    spells = [i for i, node in enumerate(nodes) if node.kind == 'spell_ability']
    line, _material, span = context.row
    gate = explicit_capabilities_gate((CIPHER_CAPABILITY, 'continuous.ability.fixed_query_grant'), capability_registry=capability_registry, capability_profile=capability_profile)
    extra = ()
    if gate.blockers or not spells:
        extra = (append_residual(residuals, kind='dependency_contract', text=line, span=span,
            reason='Cipher requires a complete spell body and trusted encoding lifecycle', blockers=gate.blockers or ('complete spell body',)),)
    if spells:
        slot = spells[-1]
        node = nodes[slot]
        child_gate = explicit_capabilities_gate((*node.capability_dependencies, CIPHER_CAPABILITY),
            capability_registry=capability_registry, capability_profile=capability_profile)
        nodes[slot] = replace(node, effects=(*node.effects, {'op': CIPHER_ENCODE_OPERATION}),
            handlers=(*node.handlers, {'handler_id': CIPHER_HANDLER, 'schema_version': 1, 'event': 'resolve'}),
            exact=node.exact and not child_gate.blockers, capability_dependencies=child_gate.capabilities,
            capability_closure=child_gate.closure.reachable if child_gate.closure else (),
            capability_profile=child_gate.closure.profile if child_gate.closure else None,
            capability_fingerprint=child_gate.closure.fingerprint if child_gate.closure else None,
            runtime_coverage=tuple(dict.fromkeys((*node.runtime_coverage, 'cipher_spell_resolution'))))
    nodes.append(OracleNode(node_id=face.face_id + ':cipher-exile', kind='static_ability', text=line, span=span,
        active_zone='exile', event='characteristics.evaluate', lowerable=True, exact=not extra,
        template_id='cipher-exile-grant-v1', handlers=({'handler_id': CIPHER_GRANT_HANDLER, 'schema_version': 1,
            'event': 'characteristics.evaluate'},), mechanics=('cipher',), residual_ids=extra,
        capability_dependencies=gate.capabilities, capability_closure=gate.closure.reachable if gate.closure else (),
        capability_profile=gate.closure.profile if gate.closure else None,
        capability_fingerprint=gate.closure.fingerprint if gate.closure else None))
    return replace(face, nodes=tuple(nodes), residuals=tuple(residuals))
