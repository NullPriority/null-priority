from __future__ import annotations

"""Closed compiler for dynamic graveyard Encore {X}, where X is mana value grants."""

from dataclasses import replace

from . import regex_working_set as re
from .combat_entry_activation_nodes import fixed_encore_keyword_node
from .descriptor_template_common import descriptor_envelope
from .static_runtime_nodes import runtime_handler_node
from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..combat_entry_activations import ENCORE_MECHANIC_ID
from ..semantic_runtime.graveyard_encore_grants import (
    GRAVEYARD_ENCORE_MV_COST_SOURCE,
    GRAVEYARD_ENCORE_MV_GRANT_CAPABILITY,
    GRAVEYARD_ENCORE_MV_GRANT_HANDLER,
    GRAVEYARD_ENCORE_MV_TEMPLATE_ID,
    SLIVER_GRAVEYARD_CREATURE_PREDICATE,
    GraveyardEncoreGrantHandler,
)


_CLOSED_GRANTS = (
    (
        re.compile(
            r"Each Sliver creature card in your graveyard has "
            r"encore \{X\}, where X is its mana value\.",
            re.IGNORECASE,
        ),
        SLIVER_GRAVEYARD_CREATURE_PREDICATE,
    ),
)


def compile_graveyard_encore_grant(*, material_line: str):
    """Return the closed recipient predicate for a matching graveyard Encore {MV} grant."""
    text = " ".join(material_line.strip().split())
    for pattern, predicate in _CLOSED_GRANTS:
        if pattern.fullmatch(text) is not None:
            return predicate
    return None


def compile_graveyard_encore_nodes(
    *,
    record,
    face_id,
    node_id,
    line,
    material_line,
    span,
    capability_registry,
    capability_profile,
    residuals,
):
    predicate = compile_graveyard_encore_grant(material_line=material_line)
    if predicate is None or capability_registry is None:
        return None
    if capability_registry.capability(GRAVEYARD_ENCORE_MV_GRANT_CAPABILITY) is None:
        return None
    from .attached_granted_ability_nodes import (
        GRANTED_ACTIVATED_ABILITY_KIND,
        attached_granted_program_ability_id,
    )

    ability_id = attached_granted_program_ability_id(
        kind=GRANTED_ACTIVATED_ABILITY_KIND,
        face_id=face_id,
        line=span.line,
    )
    inner_text = "Encore {0}"
    inner = fixed_encore_keyword_node(
        node_id=f"{node_id}:granted",
        line=inner_text,
        material_line=inner_text,
        span=span,
        mechanics=(ENCORE_MECHANIC_ID,),
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        residuals=residuals,
    )
    if inner is None or not inner.exact:
        return None
    handler = GraveyardEncoreGrantHandler()
    descriptor = descriptor_envelope(
        GRAVEYARD_ENCORE_MV_GRANT_HANDLER,
        handler.event,
        predicate=predicate.to_dict(),
        cost_source=GRAVEYARD_ENCORE_MV_COST_SOURCE,
        child_semantic_key=f"{record.oracle_id}:{ability_id}",
    )
    try:
        handler.validate(descriptor)
    except (TypeError, ValueError):
        return None
    outer = runtime_handler_node(
        node_id=node_id,
        line=line,
        span=span,
        kind="static_ability",
        event=handler.event,
        compiled=(GRAVEYARD_ENCORE_MV_TEMPLATE_ID, descriptor, handler.capability_dependencies),
        runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,),
        dependency_reason=(
            f"Graveyard Encore mana-value grant requires {GRAVEYARD_ENCORE_MV_GRANT_CAPABILITY}"
        ),
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        residuals=residuals,
    )
    return outer, replace(inner, kind=GRANTED_ACTIVATED_ABILITY_KIND)


__all__ = ["compile_graveyard_encore_grant", "compile_graveyard_encore_nodes"]
