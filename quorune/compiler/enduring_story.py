"""Exact Storied keyword binding through the public designation owner."""
from ..rules.enduring_story import STORIED_CAPABILITY, STORIED_TEMPLATE, story_descriptor
from .static_runtime_nodes import runtime_handler_node


def storied_keyword_node(*, node_id, line, material_line, span, capability_registry, capability_profile, residuals, **_unused):
    if material_line.strip().casefold().rstrip('.') != 'storied':
        return None
    return runtime_handler_node(node_id=node_id,line=line,span=span,
        compiled=(STORIED_TEMPLATE,story_descriptor(),STORIED_CAPABILITY),kind='static_ability',event='characteristics.evaluate',
        dependency_reason='Storied requires its persistent public designation owner.',
        capability_registry=capability_registry,capability_profile=capability_profile,residuals=residuals)
