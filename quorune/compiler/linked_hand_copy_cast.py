"""Lower the exact optional instant imprint and its paid linked-copy activation."""

from hashlib import sha256

from ..linked_exile_return_model import LINKED_ABILITY_BINDING_PREFIX
from ..rules.linked_hand_copy_cast import (
    COPY_CHOICE, COPY_REQUIREMENTS, COPY_TEXT, IMPRINT_CHOICE, IMPRINT_REQUIREMENTS, IMPRINT_TEXT, paired_effect,
)
from ..rules.linked_hand_mana_model import normalized
from .dependency_gate import explicit_capabilities_gate
from .linked_hand_mana import _closed_node


def paired_linked_hand_copy_cast(nodes, residuals, *, oracle_id, face_id, source_types,
                                 capability_registry, capability_profile):
    if len(nodes) != 2 or "artifact" not in source_types:
        return nodes
    entry, activation = nodes
    if (normalized(entry.text).removeprefix("imprint — ") != IMPRINT_TEXT
            or normalized(activation.text) != COPY_TEXT
            or (entry.kind, entry.event, entry.active_zone) != ("triggered_ability", "permanent.enter.self", "battlefield")
            or (activation.kind, activation.event, activation.active_zone) != ("activated_ability", "activate", "battlefield")
            or entry.event_condition is not None or entry.target_schema is not None or activation.target_schema is not None):
        return nodes
    gates = tuple(explicit_capabilities_gate(
        requirements, capability_registry=capability_registry, capability_profile=capability_profile,
    ) for requirements in (IMPRINT_REQUIREMENTS, COPY_REQUIREMENTS))
    if any(gate.blockers or gate.closure is None for gate in gates):
        return nodes
    identity = f"{oracle_id}:{face_id}:{entry.span.line}:{activation.span.line}"
    pair = LINKED_ABILITY_BINDING_PREFIX + sha256(identity.encode()).hexdigest()[:24]
    retired = {*entry.residual_ids, *activation.residual_ids}
    residuals[:] = [residual for residual in residuals if residual.residual_id not in retired]
    return [
        _closed_node(entry, gates[0], template_id="linked-hand-instant-imprint-v1",
                     effects=(paired_effect(IMPRINT_CHOICE, pair),)),
        _closed_node(activation, gates[1], template_id="linked-exile-copy-cast-v1",
                     effects=(paired_effect(COPY_CHOICE, pair),)),
    ]
