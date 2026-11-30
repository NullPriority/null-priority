"""Lower a nonland hand imprint and its linked card-type cost consumer."""

from hashlib import sha256

from ..linked_exile_return_model import LINKED_ABILITY_BINDING_PREFIX
from ..rules.linked_hand_mana_model import normalized
from ..rules.nonland_imprint_cost import REQUIREMENTS, nonland_imprint_cost_descriptor, nonland_imprint_effect
from .dependency_gate import explicit_capabilities_gate
from .linked_hand_mana import _closed_node


def paired_nonland_imprint_cost(nodes, residuals, *, oracle_id, face_id, source_types,
                                 capability_registry, capability_profile):
    if len(nodes) != 2 or "artifact" not in source_types:
        return nodes
    entry, consumer = nodes
    if (normalized(entry.text).removeprefix("imprint — ") !=
            "when this artifact enters, you may exile a nonland card from your hand."
            or normalized(consumer.text) !=
            "spells you cast that share a card type with the exiled card cost {2} less to cast."
            or (entry.kind, entry.event, entry.active_zone) != ("triggered_ability", "permanent.enter.self", "battlefield")
            or (consumer.kind, consumer.event, consumer.active_zone) != ("static_ability", "continuous", "battlefield")
            or entry.target_schema is not None or entry.event_condition is not None
            or consumer.target_schema is not None or consumer.event_condition is not None):
        return nodes
    gate = explicit_capabilities_gate(REQUIREMENTS, capability_registry=capability_registry,
                                     capability_profile=capability_profile)
    if gate.blockers or gate.closure is None:
        return nodes
    identity = f"{oracle_id}:{face_id}:{entry.span.line}:{consumer.span.line}"
    pair = LINKED_ABILITY_BINDING_PREFIX + sha256(identity.encode()).hexdigest()[:24]
    retired = {*entry.residual_ids, *consumer.residual_ids}
    residuals[:] = [residual for residual in residuals if residual.residual_id not in retired]
    return [
        _closed_node(entry, gate, template_id="linked-nonland-hand-imprint-v1", effects=(nonland_imprint_effect(pair),)),
        _closed_node(consumer, gate, template_id="linked-imprint-card-type-discount-v1", event="cast.cost.modify",
                     handlers=(nonland_imprint_cost_descriptor(pair),)),
    ]
