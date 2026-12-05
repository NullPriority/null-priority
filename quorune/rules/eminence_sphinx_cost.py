"""Original Sphinx Eminence compiler adapter."""
from _quorune_rules_native import native_eminence_sphinx_cost_body

from .eminence_subtype_costs import CAPABILITY, EVENT, EminenceSubtypeCostHandler, runtime_dependencies
from .source_references import SourceReferenceSpec


class EminenceSphinxCostHandler(EminenceSubtypeCostHandler):
    __slots__ = ()

    def __init__(self):
        super().__init__('sphinx')


_HANDLER = EminenceSphinxCostHandler()
HANDLER = _HANDLER.handler_id
TEMPLATE = _HANDLER.template


def descriptor():
    return _HANDLER.descriptor()


def compiler_component(text, *, card_name):
    subject = native_eminence_sphinx_cost_body(' '.join(text.split()))
    if subject is None or not SourceReferenceSpec(card_name).matches(subject):
        return None
    return TEMPLATE, descriptor(), (CAPABILITY,)
