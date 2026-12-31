"""Lower the declare-attackers self-entry window separately from resolution."""
from ..rules.attack_reselection import DEPENDENCIES, EFFECT, TARGET
from .gated_node import build_gated_triggered_node


def reselection_node(*, node_id, line, material_line, span, capability_registry, capability_profile, residuals):
    if " ".join(material_line.casefold().split()) != (
            "when this artifact enters during the declare attackers step, you may reselect which "
            "player or permanent target attacking creature is attacking."):
        return None
    return build_gated_triggered_node(
        node_id=node_id, line=line, span=span, dependencies=DEPENDENCIES,
        capability_registry=capability_registry, capability_profile=capability_profile,
        residuals=residuals, event="permanent.enter.self",
        reason="Attack reselection requires the current defending recipient and attacking target",
        template_id="declare-attackers-entry-reselect-v1", effects=(dict(EFFECT),),
        target_schema=dict(TARGET),
        mechanics=("cr-603-handling-triggered-abilities", "cr-115-targets"),
    )


def reselection_batch_node(*, node_id, line, material_line, span, capability_registry, capability_profile, residuals):
    from ..rules.attack_reselection_batch import DEPENDENCIES as BATCH_DEPS, EFFECT as BATCH_EFFECT, TEMPLATE as BATCH_TEMPLATE

    normalized = " ".join(material_line.casefold().split())
    if normalized != (
        "when this creature enters during the declare attackers step, for each attacking creature, "
        "you may reselect which player or permanent that creature is attacking."
    ):
        return None
    return build_gated_triggered_node(
        node_id=node_id, line=line, span=span, dependencies=BATCH_DEPS,
        capability_registry=capability_registry, capability_profile=capability_profile,
        residuals=residuals, event="permanent.enter.self",
        reason="Batch attack reselection requires the current defending recipients for attacking creatures",
        template_id=BATCH_TEMPLATE, effects=(dict(BATCH_EFFECT),),
        mechanics=("cr-603-handling-triggered-abilities",),
    )
